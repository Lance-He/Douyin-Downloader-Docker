from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, Query, Request

from ..context import AppContext
from ..errors import ApiError
from ..security import SESSION_DAYS, token_hash
from ..timeutil import to_db

SESSION_COOKIE = "dy_session"
PASSWORD_KEY = "password_hash"


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


async def is_initialized(ctx: AppContext) -> bool:
    return bool(await ctx.db.kv_get(PASSWORD_KEY))


async def session_valid(ctx: AppContext, token: str | None) -> bool:
    if not token:
        return False
    row = await ctx.db.fetchone("SELECT expires_at FROM sessions WHERE token_hash=?", (token_hash(token),))
    return bool(row) and row["expires_at"] > to_db(ctx.clock.now())


async def require_auth(request: Request, ctx: AppContext = Depends(get_ctx)) -> None:
    if not await is_initialized(ctx):
        raise ApiError(401, "not_initialized", "尚未完成首次设置")
    token = request.cookies.get(SESSION_COOKIE)
    if not await session_valid(ctx, token):
        raise ApiError(401, "unauthorized", "请先登录")
    request.state.session_token = token


def session_expiry(ctx: AppContext) -> str:
    return to_db(ctx.clock.now() + timedelta(days=SESSION_DAYS))


class Paging:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> None:
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size
