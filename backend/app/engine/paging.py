"""作品列表翻页规则（与上游无关的纯逻辑，便于测试）。

上游请求失败时只设 finished=True，与“没有更多作品”无法区分，这里按原始响应判断：
- 正常结束：status_code==0、aweme_list 是列表、has_more 为假；
- 空列表但 has_more 为真：游标前进就继续，连续 3 个空页报错；
- 请求失败、未登录（缺 aweme_list）、解析失败分别抛出不同异常；
- 游标不变即报错；页数上限 remote_count/18*3+50，总数未知时 2000。
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Awaitable, Callable

from .base import EngineError, NotLoggedIn, PaginationError, ParseError, RemoteWork, RequestFailed

MAX_EMPTY_PAGES = 3
UNKNOWN_PAGE_LIMIT = 2000


def page_limit(remote_count: int | None) -> int:
    if remote_count is None or remote_count < 0:
        return UNKNOWN_PAGE_LIMIT
    return int(remote_count / 18 * 3 + 50)


def status_error(raw: dict, what: str) -> EngineError:
    """status_code != 0 时的异常。status_msg 表明未登录（含“登录”）时归为 NotLoggedIn。"""
    msg = raw.get("status_msg")
    if isinstance(msg, str) and "登录" in msg:
        return NotLoggedIn(f"{what}返回未登录：{msg}")
    return RequestFailed(f"{what}返回错误：{msg or raw.get('status_code')}")


def classify_page(raw: Any) -> tuple[list, Any, bool]:
    """返回 (原始作品列表, 新游标, has_more)。"""
    if raw is None:
        raise RequestFailed("获取作品列表失败（重试已耗尽）")
    if not isinstance(raw, dict):
        raise ParseError("作品列表响应格式无效")
    status = raw.get("status_code")
    if status is None:
        raise ParseError("作品列表响应缺少 status_code")
    if status != 0:
        raise status_error(raw, "作品列表接口")
    if "aweme_list" not in raw:
        raise NotLoggedIn("作品列表接口缺少作品字段，Cookie 可能未登录或已失效")
    items = raw["aweme_list"]
    if not isinstance(items, list):
        raise ParseError("作品列表字段不是数组")
    if "has_more" not in raw or "max_cursor" not in raw:
        raise ParseError("作品列表响应缺少翻页字段")
    return items, raw["max_cursor"], bool(raw["has_more"])


async def paginate(
    fetch_raw: Callable[[Any], Awaitable[Any]],
    parse: Callable[[list], Awaitable[list[RemoteWork]]],
    remote_count: int | None = None,
) -> AsyncIterator[list[RemoteWork]]:
    """逐页产出作品。空页不产出（避免把空页误判为“全部已在库中”）。"""
    cursor: Any = 0
    empty = 0
    limit = page_limit(remote_count)
    for _ in range(limit):
        raw = await fetch_raw(cursor)
        items, new_cursor, has_more = classify_page(raw)
        if items:
            empty = 0
            works = await parse(items)
            if works:
                yield works
        if not has_more:
            return
        if not items:
            empty += 1
            if empty >= MAX_EMPTY_PAGES:
                raise PaginationError(f"连续 {MAX_EMPTY_PAGES} 页为空但接口仍提示有更多作品，已停止")
        if str(new_cursor) == str(cursor):
            raise PaginationError("翻页游标没有前进，已停止，避免无限翻页")
        cursor = new_cursor
    raise PaginationError(f"翻页超过上限 {limit} 页，已停止")
