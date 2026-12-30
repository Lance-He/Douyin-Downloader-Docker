"""上游 TikTokDownloader 适配层。全项目只有这个文件导入上游 ``src``。

要点（对应架构设计第 3 节）：
- 导入其他上游模块之前先把 ``src.custom.VOLUME`` 改到 ``DATA_DIR/engine``；
- ``Parameter.update_params()`` 内部是同步请求，放在 daemon 线程里跑，外层超时 60 秒；
- 启动时 ``switch_language("zh_CN")``，作品类型文本在这里转成英文枚举；
- 列表/主页/详情都继承上游类，按原始响应区分“请求失败”和“无数据”；
- ``output=False`` 的上游日志（含 msToken、签名、Set-Cookie）直接丢弃，其余脱敏后写日志；
- 保留上游每次接口请求后的随机等待（降低风控风险）。
"""

from __future__ import annotations

import asyncio
import copy
import logging
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator
from urllib.parse import urlparse

from curl_cffi.requests import AsyncSession
from curl_cffi.requests.exceptions import RequestException

from ..links import extract_sec_user_id, find_short_link
from ..redact import redactor
from .base import (
    EmptyBody,
    LinkError,
    NotLoggedIn,
    ParseError,
    Profile,
    RateLimited,
    RemoteFile,
    RemoteWork,
    RequestFailed,
    UserNotFound,
    WorkGone,
)
from .paging import paginate, status_error

if TYPE_CHECKING:
    from ..config import Config

log = logging.getLogger("app.engine")

PARAMS_REFRESH_SECONDS = 15 * 60
PARAMS_TIMEOUT = 60
TYPE_MAP = {"视频": "video", "图集": "gallery", "实况": "live_photo"}

_U: dict[str, Any] = {}
_BOOT_LOCK = threading.Lock()


def _bootstrap(upstream_dir: Path, engine_dir: Path) -> dict[str, Any]:
    """按正确顺序导入上游模块。"""
    with _BOOT_LOCK:
        engine_dir.mkdir(parents=True, exist_ok=True)
        if not _U:
            up = str(upstream_dir.resolve())
            if up not in sys.path:
                sys.path.insert(0, up)
            import src.custom as custom  # noqa: PLC0415  先改 VOLUME

            custom.VOLUME = engine_dir
            from src.translation import switch_language  # noqa: PLC0415

            switch_language("zh_CN")
            from src.config import Settings  # noqa: PLC0415
            from src.config import parameter as parameter_mod  # noqa: PLC0415
            from src.custom import DOWNLOAD_HEADERS  # noqa: PLC0415
            from src.extract import Extractor  # noqa: PLC0415
            from src.interface import API, Account, Detail, User  # noqa: PLC0415
            from src.storage.text import BaseTextLogger  # noqa: PLC0415

            parameter_mod.VOLUME = engine_dir
            API.init_progress_object(True)

            class Pager(Account):
                last_raw: Any = None

                def check_response(self, data_dict, *args, **kwargs):  # noqa: ANN001
                    self.last_raw = data_dict

                async def fetch(self, cursor: Any) -> Any:
                    self.response = []
                    self.finished = False
                    self.last_raw = None
                    self.cursor = cursor
                    await self.run_single("aweme_list", "", "max_cursor", "has_more")
                    return self.last_raw

            class UserReq(User):
                last_raw: Any = None

                def check_response(self, data_dict, *args, **kwargs):  # noqa: ANN001
                    self.last_raw = data_dict

            class DetailReq(Detail):
                last_raw: Any = None

                def check_response(self, data_dict, *args, **kwargs):  # noqa: ANN001
                    self.last_raw = data_dict

            _U.update(
                custom=custom,
                parameter_mod=parameter_mod,
                Settings=Settings,
                API=API,
                Pager=Pager,
                UserReq=UserReq,
                DetailReq=DetailReq,
                Extractor=Extractor,
                BaseTextLogger=BaseTextLogger,
                DOWNLOAD_HEADERS=DOWNLOAD_HEADERS,
            )
        else:
            _U["custom"].VOLUME = engine_dir
            _U["parameter_mod"].VOLUME = engine_dir
        return _U


class _UpstreamLogger:
    """上游 logger 替身：线程安全（只写 Python logging），output=False 的消息直接丢弃。"""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def run(self, *args: Any, **kwargs: Any) -> None:
        pass

    def _emit(self, level: int, text: Any, output: bool) -> None:
        if output:
            log.log(level, "%s", redactor.redact(text))

    def info(self, text: Any, output: bool = True, **kwargs: Any) -> None:
        self._emit(logging.INFO, text, output)

    def warning(self, text: Any, output: bool = True, **kwargs: Any) -> None:
        self._emit(logging.WARNING, text, output)

    def error(self, text: Any, output: bool = True, **kwargs: Any) -> None:
        self._emit(logging.ERROR, text, output)

    def debug(self, text: Any, **kwargs: Any) -> None:
        pass

    def print(self, text: Any, *args: Any, **kwargs: Any) -> None:
        self._emit(logging.INFO, text, True)


class _Console:
    """上游 console 替身：不输出终端，不允许等待输入。"""

    def _emit(self, *args: Any) -> None:
        log.info("%s", redactor.redact(" ".join(str(a) for a in args)))

    def print(self, *args: Any, **kwargs: Any) -> None:
        self._emit(*args)

    info = warning = error = print

    def debug(self, *args: Any, **kwargs: Any) -> None:
        pass

    def input(self, *args: Any, **kwargs: Any) -> str:
        raise RuntimeError("服务模式下不允许等待终端输入")


class _CookieObject:
    STATE_KEY = "sessionid_ss"


EMPTY_BODY = "抖音返回了空内容，Cookie 可能已失效"
EMPTY_BODY_MIDWAY = "抖音中途返回了空内容，可能是请求过多被临时限制"
ORIGINAL_URL = "https://www.douyin.com/aweme/v1/play/?video_id={uri}&ratio=default"


def _int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def list_best(raw: dict) -> dict:
    """清晰度列表最高档的宽、高、大小、编码（排序与上游 __extract_video_download 一致）。"""
    video = raw.get("video") or {}
    rates = video.get("bit_rate") or []
    best = None
    best_key = None
    for r in rates:
        if not isinstance(r, dict):
            continue
        pa = r.get("play_addr") or {}
        h, w = pa.get("height") or 0, pa.get("width") or 0
        key = (max(h, w), r.get("FPS") or 0, r.get("bit_rate") or 0, pa.get("data_size") or 0)
        if best_key is None or key > best_key:
            best, best_key = r, key
    if best is None:
        pa = video.get("play_addr") or {}
        return {"width": _int(pa.get("width")), "height": _int(pa.get("height")),
                "size": _int(pa.get("data_size")), "codec": None}
    pa = best.get("play_addr") or {}
    h265 = best.get("is_h265") or best.get("is_bytevc1")
    return {"width": _int(pa.get("width")), "height": _int(pa.get("height")), "size": _int(pa.get("data_size")),
            "codec": "h265" if h265 else "h264"}


class _Probe:
    """包装上游的 HTTP 客户端，记录最近一次响应是不是“200 但内容为空”。

    2026-12 实测：Cookie 无效时三个接口都返回 200 + 空内容，而不是“未登录”；
    上游只会报 JSON 解析失败，与网络错误无法区分。
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self.empty = False

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        self.empty = False
        response = await getattr(self._client, method)(*args, **kwargs)
        self.empty = response.status_code == 200 and not response.content
        return response

    async def get(self, *args: Any, **kwargs: Any) -> Any:
        return await self._call("get", *args, **kwargs)

    async def post(self, *args: Any, **kwargs: Any) -> Any:
        return await self._call("post", *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def _first(lst: Any, index: int = 0) -> Any:
    if isinstance(lst, list) and lst:
        try:
            return lst[index]
        except IndexError:
            return None
    return None


def _url_key(url: str) -> str:
    return urlparse(url).path if url else ""


class UpstreamDouyinEngine:
    def __init__(self, config: "Config") -> None:
        self.config = config
        self._u = _bootstrap(config.upstream_dir, config.engine_dir)
        self._cookie = ""
        self._param: Any = None
        self._extractor: Any = None
        self._fresh_at: float | None = None
        self._lock = asyncio.Lock()
        self._link_sem = asyncio.Semaphore(3)

    # 参数 ----------------------------------------------------------------
    def _build_param(self, cookie: str) -> Any:
        settings = copy.deepcopy(self._u["Settings"].default)
        settings.update(
            cookie=cookie,
            cookie_tiktok="",
            root="",
            storage_format="",
            proxy="",
            proxy_tiktok="",
            max_retry=3,  # 首次 + 3 次重试
            timeout=10,
            max_pages=0,
            download=True,
            original_quality=False,
            douyin_platform=True,
            tiktok_platform=False,
            run_command="",
            ffmpeg="",
        )
        param = self._u["parameter_mod"].Parameter(
            settings=None,
            cookie_object=_CookieObject(),
            logger=_UpstreamLogger,
            console=_Console(),
            recorder=None,
            **settings,
        )
        param.set_headers_cookie()
        return param

    async def _reset_globals(self) -> None:
        if self._param is not None:
            try:
                await self._param.close_client()
            except Exception:  # noqa: BLE001
                pass
        self._u["DOWNLOAD_HEADERS"].pop("Cookie", None)
        api = self._u["API"]
        api.params["msToken"] = ""
        api.params["uifid"] = ""

    async def set_cookie(self, cookie: str) -> None:
        async with self._lock:
            redactor.add_cookie(cookie)
            await self._reset_globals()
            self._cookie = cookie
            self._param = await asyncio.to_thread(self._build_param, cookie)
            self._extractor = self._u["Extractor"](self._param)
            self._fresh_at = None

    async def _ensure(self) -> None:
        if self._param is None:
            await self.set_cookie(self._cookie)
        await self._refresh_params()

    async def _refresh_params(self) -> None:
        if self._fresh_at is not None and time.monotonic() - self._fresh_at < PARAMS_REFRESH_SECONDS:
            return
        param = self._param
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()

        def _done(exc: BaseException | None) -> None:
            if not fut.done():
                if exc is None:
                    fut.set_result(None)
                else:
                    fut.set_exception(exc)

        def target() -> None:
            exc: BaseException | None = None
            try:
                asyncio.run(param.update_params())
            except BaseException as e:  # noqa: BLE001
                exc = e
            try:
                loop.call_soon_threadsafe(_done, exc)
            except RuntimeError:
                pass  # 事件循环已关闭（进程退出中）

        threading.Thread(target=target, name="douyin-update-params", daemon=True).start()
        try:
            await asyncio.wait_for(asyncio.shield(fut), PARAMS_TIMEOUT)
        except TimeoutError:
            log.warning("更新抖音请求参数超时（%s 秒），沿用旧参数", PARAMS_TIMEOUT)
        except Exception as e:  # noqa: BLE001
            log.warning("更新抖音请求参数失败，沿用旧参数：%s", redactor.redact(e))
        self._fresh_at = time.monotonic()

    def download_headers(self) -> dict[str, str]:
        if self._param is None:
            return {}
        headers = {k: v for k, v in self._param.headers_download.items() if k.lower() != "range"}
        return headers

    def original_url(self, uri: str) -> str:
        return ORIGINAL_URL.format(uri=uri)

    def original_headers(self) -> dict[str, str]:
        # 实测原画地址不带 Cookie 也可用；保留 Referer、UA
        return {k: v for k, v in self.download_headers().items() if k.lower() not in ("cookie", "range")}

    # 解析 ----------------------------------------------------------------
    async def _parse(self, items: list[dict]) -> list[RemoteWork]:
        raw_by_id = {str(i.get("aweme_id")): i for i in items if isinstance(i, dict) and i.get("aweme_id")}
        try:
            parsed = await self._extractor.run(items, self._u["BaseTextLogger"](), type_="detail")
        except Exception as e:  # noqa: BLE001
            raise ParseError(f"作品数据解析失败：{type(e).__name__}") from e
        works = []
        for d in parsed:
            raw = raw_by_id.get(str(d.get("id")))
            if raw is None:
                continue
            works.append(self._to_remote(d, raw))
        return works

    @staticmethod
    def _to_remote(d: dict, raw: dict) -> RemoteWork:
        type_ = TYPE_MAP.get(d.get("type", ""))
        if type_ is None:
            raise ParseError(f"未知的作品类型：{d.get('type')}")
        aweme_id = str(d["id"])
        ts = raw.get("create_time") or d.get("create_timestamp") or 0
        published = datetime.fromtimestamp(int(ts), UTC)
        images = raw.get("images") or []
        files: list[RemoteFile] = []
        duration: int | None = None
        cover: str | None = None
        if type_ == "video":
            url = d.get("downloads") or ""
            uri = d.get("uri") or ""
            best = list_best(raw)
            files.append(RemoteFile(url=url, key=uri or _url_key(url), kind="video",
                                    width=_int(d.get("width")) or best["width"],
                                    height=_int(d.get("height")) or best["height"],
                                    size=best["size"], codec=best["codec"], uri=uri))
            ms = (raw.get("video") or {}).get("duration") or 0
            duration = round(ms / 1000) if ms else None
            cover = d.get("static_cover") or None
        else:
            downloads = d.get("downloads") or []
            for i, url in enumerate(downloads):
                img = images[i] if i < len(images) and isinstance(images[i], dict) else {}
                kind = "video" if (type_ == "live_photo" and img.get("video")) else "image"
                files.append(RemoteFile(url=url or "", key=_url_key(url or ""), kind=kind))
            first = images[0] if images and isinstance(images[0], dict) else {}
            cover = _first(first.get("url_list"), -1) or None
        author = raw.get("author") or {}
        return RemoteWork(
            aweme_id=aweme_id,
            title=(raw.get("desc") or "").strip(),
            type=type_,  # type: ignore[arg-type]
            published_at=published,
            duration=duration,
            share_url=d.get("share_url") or "",
            is_top=bool(raw.get("is_top")),
            cover_url=cover,
            files=files,
            author_name=author.get("nickname") or "",
            author_sec_user_id=author.get("sec_uid") or "",
        )

    # 协议方法 ------------------------------------------------------------
    async def get_profile(self, sec_user_id: str) -> Profile:
        await self._ensure()
        req = self._u["UserReq"](self._param, sec_user_id=sec_user_id)
        req.client = probe = _Probe(req.client)
        await req.run()
        raw = req.last_raw
        if raw is None:
            if probe.empty:
                raise EmptyBody(EMPTY_BODY)
            raise RequestFailed("获取博主主页信息失败（重试已耗尽）")
        if not isinstance(raw, dict) or raw.get("status_code") is None:
            raise ParseError("博主主页响应格式无效")
        if raw.get("status_code") != 0:
            raise status_error(raw, "博主主页接口")
        if "user" not in raw:
            raise ParseError("博主主页响应缺少 user 字段")
        user = raw.get("user")
        if not user:
            raise UserNotFound()
        count = user.get("aweme_count")
        if not isinstance(count, int) or count < 0:
            count = None
        avatar = (
            _first((user.get("avatar_larger") or {}).get("url_list"))
            or _first((user.get("avatar_300x300") or {}).get("url_list"))
            or _first((user.get("avatar_thumb") or {}).get("url_list"))
        )
        return Profile(
            sec_user_id=sec_user_id,
            uid=str(user.get("uid") or ""),
            nickname=user.get("nickname") or "",
            avatar_url=avatar,
            aweme_count=count,
        )

    async def iter_pages(self, sec_user_id: str, remote_count: int | None = None) -> AsyncIterator[list[RemoteWork]]:
        await self._ensure()
        pager = self._u["Pager"](self._param, sec_user_id=sec_user_id)
        pager.set_referer(f"{pager.domain}user/{sec_user_id}")
        pager.client = probe = _Probe(pager.client)
        succeeded = False

        async def fetch(cursor: Any) -> Any:
            nonlocal succeeded
            await self._refresh_params()  # 任务中每 15 分钟刷新一次
            raw = await pager.fetch(cursor)
            if raw is None and probe.empty:
                # 前面的页成功过，说明 Cookie 可用，不能因此把它标为失效
                raise RateLimited(EMPTY_BODY_MIDWAY) if succeeded else EmptyBody(EMPTY_BODY)
            succeeded = succeeded or raw is not None
            return raw

        async for page in paginate(fetch, self._parse, remote_count):
            yield page

    async def get_work(self, aweme_id: str) -> RemoteWork:
        await self._ensure()
        req = self._u["DetailReq"](self._param, detail_id=aweme_id)
        req.client = probe = _Probe(req.client)
        await req.run()
        raw = req.last_raw
        if raw is None:
            if probe.empty:
                raise EmptyBody(EMPTY_BODY)
            raise RequestFailed("获取作品详情失败（重试已耗尽）")
        if not isinstance(raw, dict) or raw.get("status_code") is None:
            raise ParseError("作品详情响应格式无效")
        if raw.get("status_code") != 0:
            raise status_error(raw, "作品详情接口")
        if "aweme_detail" not in raw:
            raise NotLoggedIn("作品详情接口缺少作品字段，Cookie 可能未登录或已失效")
        detail = raw.get("aweme_detail")
        if not detail:
            raise WorkGone()
        works = await self._parse([detail])
        if not works:
            raise WorkGone()
        return works[0]

    async def resolve_link(self, text: str) -> str:
        url = find_short_link(text)
        if not url:
            raise LinkError("没有找到 v.douyin.com 短链接")
        async with self._link_sem:
            try:
                async with AsyncSession(impersonate="chrome", timeout=10) as s:
                    for _ in range(4):
                        r = await s.get(url, allow_redirects=False)
                        loc = r.headers.get("location") or ""
                        target = loc or str(r.url)
                        if sec := extract_sec_user_id(target):
                            return sec
                        if not loc:
                            break
                        url = loc
            except RequestException as e:
                raise RequestFailed(f"短链接请求失败：{type(e).__name__}") from e
        raise LinkError("短链接指向的不是博主主页")

    async def close(self) -> None:
        if self._param is not None:
            try:
                await self._param.close_client()
            except Exception:  # noqa: BLE001
                pass
