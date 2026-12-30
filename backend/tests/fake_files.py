"""本地假文件服务器：可模拟 Range / 不支持 Range、403、断流、ETag 变化、慢速、返回 HTML 等。

在独立线程里运行自己的事件循环，测试进程和子进程（通过 URL）都能用。
"""

from __future__ import annotations

import asyncio
import re
import threading
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

_RANGE = re.compile(r"bytes=(\d+)-(\d*)")
_REASONS = {200: "OK", 206: "Partial Content", 302: "Found", 403: "Forbidden", 404: "Not Found", 410: "Gone",
            416: "Range Not Satisfiable", 500: "Internal Server Error", 503: "Service Unavailable"}


@dataclass
class FileSpec:
    data: bytes
    content_type: str = "video/mp4"
    etag: str | None = '"v1"'
    ranges: bool = True
    statuses: list[int] = field(default_factory=list)  # 每次请求依次取一个；非 200 时直接返回该状态
    drops: list[int | None] = field(default_factory=list)  # 每次请求依次取一个：发送 n 字节正文后断开
    delay: float = 0.0  # 每块之间的延迟（秒）。Windows 上 asyncio 计时精度约 16 毫秒，小于 0.02 基本无效
    chunk: int = 16 * 1024
    tokens: set[str] | None = None  # 设置后，查询参数 t 不在集合中返回 403
    hits: int = 0
    ranges_seen: list[str | None] = field(default_factory=list)
    fail_always: int | None = None  # 每次都返回该状态
    redirects: list[str] = field(default_factory=list)  # 依次（循环）302 跳转到这些文件名，模拟每次跳到不同 CDN
    etags: list[str] = field(default_factory=list)  # 依次（循环）使用的 ETag，模拟不同 CDN 的 ETag 不同
    hangs: list[float] = field(default_factory=list)  # 每次请求依次取一个：先等待这么多秒再响应（模拟超时）
    headers_seen: list[dict] = field(default_factory=list)
    resp_headers: dict[str, str] = field(default_factory=dict)  # 额外的响应头（如 Set-Cookie）


class FakeFileServer:
    def __init__(self) -> None:
        self.specs: dict[str, FileSpec] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.port = 0
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._server: asyncio.AbstractServer | None = None

    # 管理 ----------------------------------------------------------------
    def start(self, port: int = 0, host: str = "127.0.0.1") -> "FakeFileServer":
        self._host = host

        def run() -> None:
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            self._server = self.loop.run_until_complete(asyncio.start_server(self._handle, host, port))
            self.port = self._server.sockets[0].getsockname()[1]
            self._ready.set()
            self.loop.run_forever()

        self._thread = threading.Thread(target=run, name="fake-files", daemon=True)
        self._thread.start()
        self._ready.wait(10)
        return self

    def stop(self) -> None:
        if self.loop and self._server:
            async def _close() -> None:
                self._server.close()

            asyncio.run_coroutine_threadsafe(_close(), self.loop).result(5)
            self.loop.call_soon_threadsafe(self.loop.stop)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def add(self, name: str, data: bytes, **kwargs) -> FileSpec:  # noqa: ANN003
        spec = FileSpec(data=data, **kwargs)
        self.specs[name] = spec
        return spec

    def url(self, name: str, token: str | None = None) -> str:
        return f"{self.base}/f/{name}" + (f"?t={token}" if token else "")

    # 处理请求 ------------------------------------------------------------
    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await reader.readuntil(b"\r\n\r\n")
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            writer.close()
            return
        lines = raw.decode("latin-1").split("\r\n")
        try:
            method, target, _ = lines[0].split(" ", 2)
        except ValueError:
            writer.close()
            return
        headers = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        u = urlparse(target)
        name = u.path.split("/f/", 1)[-1] if u.path.startswith("/f/") else ""
        spec = self.specs.get(name)
        try:
            if spec is None:
                await self._simple(writer, 404, b"not found")
                return
            spec.hits += 1
            spec.ranges_seen.append(headers.get("range"))
            spec.headers_seen.append(headers)
            if spec.hangs:
                wait = spec.hangs.pop(0)
                if wait:
                    await asyncio.sleep(wait)
            if spec.redirects:
                target = spec.redirects[(spec.hits - 1) % len(spec.redirects)]
                await self._head(writer, 302, {"Location": f"/f/{target}", "Content-Length": "0",
                                               "Connection": "close"})
                return
            token = (parse_qs(u.query).get("t") or [None])[0]
            if spec.tokens is not None and token not in spec.tokens:
                await self._simple(writer, 403, b"<html>forbidden</html>", "text/html")
                return
            if spec.fail_always:
                await self._simple(writer, spec.fail_always, b"error")
                return
            if spec.statuses:
                st = spec.statuses.pop(0)
                if st != 200:
                    await self._simple(writer, st, b"error")
                    return
            data = spec.data
            start = 0
            status = 200
            rng = headers.get("range")
            extra = {}
            if spec.ranges and rng and (m := _RANGE.match(rng)):
                start = int(m.group(1))
                if start >= len(data) and len(data) > 0:
                    await self._simple(writer, 416, b"")
                    return
                status = 206
                last = min(int(m.group(2)), len(data) - 1) if m.group(2) else len(data) - 1
                extra["Content-Range"] = f"bytes {start}-{last}/{len(data)}"
                data = data[:last + 1]
            body = data[start:]
            hdr = {
                "Content-Type": spec.content_type,
                "Content-Length": str(len(body)),
                "Connection": "close",
                **extra,
                **spec.resp_headers,
            }
            etag = spec.etags[(spec.hits - 1) % len(spec.etags)] if spec.etags else spec.etag
            if etag:
                hdr["ETag"] = etag
            if spec.ranges:
                hdr["Accept-Ranges"] = "bytes"
            await self._head(writer, status, hdr)
            if method == "HEAD":
                return
            drop = spec.drops.pop(0) if spec.drops else None
            sent = 0
            while sent < len(body):
                n = spec.chunk
                if drop is not None:
                    n = min(n, drop - sent)
                    if n <= 0:
                        writer.transport.abort()
                        return
                writer.write(body[sent:sent + n])
                await writer.drain()
                sent += n
                if spec.delay:
                    await asyncio.sleep(spec.delay)
            if drop is not None and sent >= drop and drop < len(body):
                writer.transport.abort()
                return
        except (ConnectionError, OSError):
            return
        finally:
            if not writer.is_closing():
                try:
                    writer.close()
                except Exception:  # noqa: BLE001
                    pass

    async def _head(self, writer: asyncio.StreamWriter, status: int, headers: dict[str, str]) -> None:
        text = f"HTTP/1.1 {status} {_REASONS.get(status, 'X')}\r\n"
        text += "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n"
        writer.write(text.encode("latin-1"))
        await writer.drain()

    async def _simple(self, writer: asyncio.StreamWriter, status: int, body: bytes,
                      ctype: str = "text/plain") -> None:
        await self._head(writer, status, {"Content-Type": ctype, "Content-Length": str(len(body)),
                                          "Connection": "close"})
        writer.write(body)
        await writer.drain()
