"""下载单个文件：流式写盘、断点续传、重试、校验大小。

续传条件：响应为 206、Content-Range 起点等于本地大小、总大小及 ETag（若有）与记录一致；
否则清空重下。刷新后的地址可能是另一个码率，直接拼接会损坏文件。
临时文件大小已等于记录的总大小时直接视为完成，不再请求；遇到 416 时清空后从头下载。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from curl_cffi.curl import CurlError
from curl_cffi.requests import AsyncSession
from curl_cffi.requests.exceptions import RequestException

from .clock import Clock
from .naming import mime_from_header, sniff_mime
from .redact import redactor

log = logging.getLogger(__name__)

BACKOFF = (5, 15, 45)  # 首次失败后最多重试 3 次
REFRESH_STATUSES = (403, 404, 410)
_BAD_MIMES = {"text/html", "application/json", "text/json", "text/plain", "application/xml", "text/xml"}
_CONTENT_RANGE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", re.IGNORECASE)
WRITE_BUFFER = 512 * 1024


class FetchError(Exception):
    """kind: http / connection / content / gone / io"""

    def __init__(self, kind: str, message: str, status: int | None = None) -> None:
        message = redactor.redact(message)
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status

    @property
    def retryable(self) -> bool:
        return self.kind in ("http", "connection", "content")


@dataclass
class FetchResult:
    path: Path
    mime: str
    size: int


RefreshFn = Callable[[], Awaitable[tuple[str, str]]]


def parse_content_range(value: str | None) -> tuple[int, int | None] | None:
    m = _CONTENT_RANGE.match((value or "").strip())
    if not m:
        return None
    total = None if m.group(3) == "*" else int(m.group(3))
    return int(m.group(1)), total


class Fetcher:
    def __init__(
        self,
        tmp_dir: Path,
        clock: Clock,
        *,
        session_factory: Callable[[], AsyncSession] | None = None,
        backoff: tuple[float, ...] = BACKOFF,
        timeout: float = 30,
    ) -> None:
        self.tmp_dir = tmp_dir
        self.clock = clock
        self.backoff = backoff
        self.timeout = timeout
        self._session_factory = session_factory or (lambda: AsyncSession(impersonate="chrome", verify=True))
        self._session: AsyncSession | None = None
        self._isolated: AsyncSession | None = None

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            self._session = self._session_factory()
        return self._session

    def _pick(self, isolated: bool) -> AsyncSession:
        """isolated：原画请求用单独的会话，每次请求前清空其 Cookie 罐，保证不带任何 Cookie。"""
        if not isolated:
            return self.session
        if self._isolated is None:
            self._isolated = self._session_factory()
        try:
            self._isolated.cookies.clear()
        except Exception:  # noqa: BLE001
            pass
        return self._isolated

    async def close(self) -> None:
        for s in (self._session, self._isolated):
            if s is not None:
                try:
                    await s.close()
                except Exception:  # noqa: BLE001
                    pass
        self._session = self._isolated = None

    # 临时文件 ------------------------------------------------------------
    def part_paths(self, name: str) -> tuple[Path, Path]:
        return self.tmp_dir / f"{name}.part", self.tmp_dir / f"{name}.meta"

    def discard(self, name: str) -> None:
        for p in self.part_paths(name):
            try:
                p.unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def _read_meta(path: Path) -> dict | None:
        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None

    # 下载 ----------------------------------------------------------------
    async def download(
        self,
        *,
        url: str,
        key: str,
        name: str,
        headers: dict[str, str],
        refresh: RefreshFn | None = None,
        on_attempt: Callable[[int], None] | None = None,
        on_progress: Callable[[int, int | None], None] | None = None,
        on_start: Callable[[int, int | None], None] | None = None,
        isolated: bool = False,
    ) -> FetchResult:
        """on_start(offset, total)：每次开始写入（含续传、从头重下）时报告本地已有的字节数；
        on_progress(downloaded, total)：downloaded 含 offset。调用方用两者之差统计新收到的字节。"""
        attempts = len(self.backoff) + 1
        last: FetchError | None = None
        for attempt in range(attempts):
            if on_attempt:
                on_attempt(attempt + 1)
            try:
                return await self._once(url, key, name, headers, on_progress, on_start, isolated)
            except FetchError as e:
                last = e
                if not e.retryable or attempt == attempts - 1:
                    raise
                log.info("下载失败（第 %d 次尝试）：%s", attempt + 1, e.message)
            await self.clock.sleep(self.backoff[attempt])
            if refresh and (last.status in REFRESH_STATUSES or last.kind == "content"):
                try:
                    url, key = await refresh()
                except FetchError:
                    raise
                except Exception as e:  # noqa: BLE001  刷新失败就沿用旧地址
                    log.info("刷新下载地址失败：%s", type(e).__name__)
        assert last
        raise last

    async def _once(self, url: str, key: str, name: str, headers: dict[str, str],
                    on_progress: Callable[[int, int | None], None] | None,
                    on_start: Callable[[int, int | None], None] | None = None,
                    isolated: bool = False) -> FetchResult:
        if not url:
            raise FetchError("content", "下载地址为空")
        part, metap = self.part_paths(name)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        meta = self._read_meta(metap)
        offset = 0
        if part.exists() and meta and meta.get("key") == key and part.stat().st_size > 0:
            offset = part.stat().st_size
            total = meta.get("total")
            if isinstance(total, int) and offset == total:
                # 已下完但还没入库（例如重新下载图集时中途取消）：直接视为完成，再请求会得到 416
                if on_start:
                    on_start(offset, total)
                return FetchResult(part, self._complete_mime(part, meta.get("mime") or ""), offset)
            if isinstance(total, int) and offset > total:
                self.discard(name)
                meta, offset = None, 0
        else:
            self.discard(name)
            meta = None
        for _ in range(2):
            h = {k: v for k, v in headers.items() if k.lower() not in ("range", "accept-encoding")}
            h["Range"] = f"bytes={offset}-"
            h["Accept-Encoding"] = "identity"
            try:
                async with self._pick(isolated).stream("GET", url, headers=h, timeout=self.timeout,
                                                       accept_encoding=None, allow_redirects=True) as r:
                    status = r.status_code
                    if status == 416 and offset > 0:
                        # 本地临时文件不短于服务器上的文件，但无法确认是同一个：清空后从头下载
                        self.discard(name)
                        meta, offset = None, 0
                        continue
                    if status not in (200, 206):
                        raise FetchError("http", f"HTTP {status}", status)
                    mime = mime_from_header(r.headers.get("content-type"))
                    if mime in _BAD_MIMES or mime.startswith("text/"):
                        raise FetchError("content", f"返回的不是文件内容（{mime}）")
                    etag = r.headers.get("etag")
                    start, total = 0, None
                    if status == 206:
                        cr = parse_content_range(r.headers.get("content-range"))
                        if cr is None:
                            raise FetchError("content", "Content-Range 无效")
                        start, total = cr
                    else:
                        cl = r.headers.get("content-length")
                        total = int(cl) if cl and cl.isdigit() else None
                    if offset > 0:
                        same = (
                            status == 206 and start == offset and meta is not None
                            and total is not None and meta.get("total") == total
                            and (not meta.get("etag") or not etag or meta.get("etag") == etag)
                        )
                        if not same:
                            self.discard(name)
                            meta = None
                            if status == 200:
                                offset = 0  # 不支持 Range：这个响应就是完整内容，从头写
                            else:
                                offset = 0
                                continue  # 起点、总大小或 ETag 不符：重新从头请求
                    elif status == 206 and start != 0:
                        raise FetchError("content", "Content-Range 起点不符")
                    metap.write_text(json.dumps({"key": key, "total": total, "etag": etag, "mime": mime}), "utf-8")
                    downloaded = offset
                    if on_start:
                        on_start(offset, total)
                    buf = bytearray()
                    with open(part, "ab" if offset > 0 else "wb") as f:
                        try:
                            async for chunk in r.aiter_content():
                                buf += chunk
                                downloaded += len(chunk)
                                if len(buf) >= WRITE_BUFFER:
                                    f.write(buf)
                                    buf.clear()
                                if on_progress:
                                    on_progress(downloaded, total)
                        finally:
                            # 断流、取消时也把已收到的内容落盘，供续传
                            if buf:
                                f.write(bytes(buf))
                                buf.clear()
                    size = part.stat().st_size
                    if total is not None and size != total:
                        raise FetchError("connection", f"下载不完整（{size}/{total} 字节）")
                    return FetchResult(part, self._complete_mime(part, mime), size)
            except FetchError:
                raise
            except (RequestException, CurlError) as e:
                raise FetchError("connection", f"网络错误：{type(e).__name__}") from e
            except OSError as e:
                raise FetchError("io", f"写入文件失败：{e.strerror or e}") from e
        raise FetchError("content", "续传校验失败")

    @staticmethod
    def _complete_mime(part: Path, mime: str) -> str:
        if not mime or mime in ("application/octet-stream", "binary/octet-stream"):
            with open(part, "rb") as f:
                mime = sniff_mime(f.read(32)) or mime or "application/octet-stream"
        return mime

    async def fetch_range(self, url: str, headers: dict[str, str], start: int, end: int, *, timeout: float = 10,
                          isolated: bool = True) -> tuple[int, int | None, bytes]:
        """取一段内容（跟随跳转）。返回 (实际起点, 总大小, 数据)；服务器不支持 Range 时起点为 0。"""
        want = end - start + 1
        h = {k: v for k, v in headers.items() if k.lower() not in ("range", "accept-encoding")}
        h["Range"] = f"bytes={start}-{end}"
        h["Accept-Encoding"] = "identity"
        try:
            async with asyncio.timeout(timeout):
                async with self._pick(isolated).stream("GET", url, headers=h, timeout=timeout,
                                                       accept_encoding=None, allow_redirects=True) as r:
                    status = r.status_code
                    if status not in (200, 206):
                        raise FetchError("http", f"HTTP {status}", status)
                    mime = mime_from_header(r.headers.get("content-type"))
                    if mime in _BAD_MIMES or mime.startswith("text/"):
                        raise FetchError("content", f"返回的不是文件内容（{mime}）")
                    got_start, total = 0, None
                    if status == 206:
                        cr = parse_content_range(r.headers.get("content-range"))
                        if cr is None:
                            raise FetchError("content", "Content-Range 无效")
                        got_start, total = cr
                    else:
                        cl = r.headers.get("content-length")
                        total = int(cl) if cl and cl.isdigit() else None
                    buf = bytearray()
                    async for chunk in r.aiter_content():
                        buf += chunk
                        if len(buf) >= want:
                            break
                    return got_start, total, bytes(buf[:want])
        except FetchError:
            raise
        except TimeoutError as e:
            raise FetchError("connection", "请求超时") from e
        except (RequestException, CurlError) as e:
            raise FetchError("connection", f"网络错误：{type(e).__name__}") from e

    async def fetch_small(self, url: str, headers: dict[str, str], max_bytes: int = 10 * 1024 * 1024
                          ) -> tuple[bytes, str] | None:
        """下载封面、头像这类小图片。失败返回 None。"""
        if not url:
            return None
        h = {k: v for k, v in headers.items() if k.lower() != "range"}
        try:
            r = await self.session.get(url, headers=h, timeout=20, allow_redirects=True)
        except (RequestException, CurlError):
            return None
        if r.status_code != 200:
            return None
        mime = mime_from_header(r.headers.get("content-type"))
        data = r.content
        if not data or len(data) > max_bytes:
            return None
        sniffed = sniff_mime(data[:32])
        if not mime.startswith("image/"):
            if not sniffed or not sniffed.startswith("image/"):
                return None
            mime = sniffed
        return data, mime


def atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
