"""抖音引擎协议与数据结构。业务代码只依赖这里，不直接导入上游。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import AsyncIterator, Literal, Protocol

WorkType = Literal["video", "gallery", "live_photo"]


@dataclass
class RemoteFile:
    url: str
    # 资源标识（视频 uri 或地址路径），用于判断续传时是不是同一个资源
    key: str
    kind: Literal["video", "image"]
    # 以下只有视频作品的主视频才有：清晰度列表最高档的宽、高、大小、编码，以及用于原画的 uri
    width: int | None = None
    height: int | None = None
    size: int | None = None
    codec: str | None = None
    uri: str = ""


@dataclass
class RemoteWork:
    aweme_id: str
    title: str
    type: WorkType
    published_at: datetime  # UTC
    duration: int | None  # 秒
    share_url: str
    is_top: bool
    cover_url: str | None
    files: list[RemoteFile]
    author_name: str = ""
    author_sec_user_id: str = ""


@dataclass
class Profile:
    sec_user_id: str
    uid: str
    nickname: str
    avatar_url: str | None
    aweme_count: int | None  # 缺失或 -1 视为未知


class EngineError(Exception):
    """引擎错误基类。message 为可直接展示的中文。"""

    def __init__(self, message: str = "") -> None:
        from ..redact import redactor  # 错误信息会写入日志和数据库，先脱敏

        message = redactor.redact(message or self.default_message)
        super().__init__(message)
        self.message = message

    default_message = "抖音接口出错"


class RequestFailed(EngineError):
    default_message = "请求抖音接口失败（重试已耗尽）"


class RateLimited(RequestFailed):
    """同一博主前面的页成功、中途返回空内容：多半是请求过多被临时限制。"""

    default_message = "抖音中途返回了空内容，可能是请求过多被临时限制"


class NotLoggedIn(EngineError):
    default_message = "接口返回未登录，Cookie 可能已失效"


class EmptyBody(NotLoggedIn):
    """接口返回 200 但内容为空。Cookie 无效时是这样，被临时限制时也是这样，需要结合上下文判断。"""

    default_message = "抖音返回了空内容，Cookie 可能已失效"


class ParseError(EngineError):
    default_message = "抖音接口返回的数据无法解析"


class PaginationError(EngineError):
    default_message = "作品列表翻页异常，已停止"


class UserNotFound(EngineError):
    default_message = "账号不存在或已注销"


class WorkGone(EngineError):
    default_message = "作品已不存在"


class LinkError(EngineError):
    default_message = "链接解析失败"


class DouyinEngine(Protocol):
    async def set_cookie(self, cookie: str) -> None: ...

    async def resolve_link(self, text: str) -> str:
        """解析 v.douyin.com 短链接，返回 sec_user_id。"""
        ...

    async def get_profile(self, sec_user_id: str) -> Profile: ...

    def iter_pages(self, sec_user_id: str, remote_count: int | None = None) -> AsyncIterator[list[RemoteWork]]: ...

    async def get_work(self, aweme_id: str) -> RemoteWork: ...

    def download_headers(self) -> dict[str, str]:
        """下载作品文件时使用的请求头（不含 Range）。"""
        ...

    def original_url(self, uri: str) -> str:
        """原画地址（会跳转到 CDN）。"""
        ...

    def original_headers(self) -> dict[str, str]:
        """探测和下载原画用的请求头：不带 Cookie，保留 Referer。"""
        ...

    async def close(self) -> None: ...
