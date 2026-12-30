"""引擎适配层。上游 ``src`` 只能在 ``app.engine.douyin`` 中导入。"""

from .base import (
    DouyinEngine,
    EmptyBody,
    EngineError,
    LinkError,
    NotLoggedIn,
    PaginationError,
    ParseError,
    Profile,
    RemoteFile,
    RemoteWork,
    RateLimited,
    RequestFailed,
    UserNotFound,
    WorkGone,
)

__all__ = [
    "DouyinEngine",
    "EmptyBody",
    "EngineError",
    "LinkError",
    "NotLoggedIn",
    "PaginationError",
    "ParseError",
    "Profile",
    "RemoteFile",
    "RemoteWork",
    "RateLimited",
    "RequestFailed",
    "UserNotFound",
    "WorkGone",
    "create_douyin_engine",
]


def create_douyin_engine(config):  # noqa: ANN001
    from .douyin import UpstreamDouyinEngine

    return UpstreamDouyinEngine(config)
