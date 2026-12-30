"""Cookie（多个）与设置接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from .. import settings_store
from ..context import AppContext
from ..errors import validation
from ..scheduler import next_run
from ..settings_store import _HHMM, SettingsModel
from ..timeutil import out
from .deps import get_ctx, require_auth

router = APIRouter(dependencies=[Depends(require_auth)])


class CreateCookieBody(BaseModel):
    name: str | None = None
    cookie: str


class PatchCookieBody(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    cookie: str | None = None


class OrderBody(BaseModel):
    ids: list[int] = Field(max_length=100)


@router.get("/cookies")
async def list_cookies(ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.cookies.list_api()


@router.post("/cookies", status_code=201)
async def create_cookie(body: CreateCookieBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    cid = await ctx.cookies.create(body.name, body.cookie)
    return await ctx.cookies.item_api(cid)


@router.put("/cookies/order")
async def order_cookies(body: OrderBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    await ctx.cookies.reorder(body.ids)
    return await ctx.cookies.list_api()


@router.patch("/cookies/{cookie_id}")
async def patch_cookie(cookie_id: int, body: PatchCookieBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    await ctx.cookies.patch(cookie_id, name=body.name, enabled=body.enabled, raw=body.cookie)
    return await ctx.cookies.item_api(cookie_id)


@router.delete("/cookies/{cookie_id}", status_code=204)
async def delete_cookie(cookie_id: int, ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.cookies.delete(cookie_id)
    return Response(status_code=204)


@router.post("/cookies/{cookie_id}/check")
async def check_cookie(cookie_id: int, ctx: AppContext = Depends(get_ctx)) -> dict:
    await ctx.worker.check_cookie(cookie_id)
    return await ctx.cookies.item_api(cookie_id)


@router.get("/settings")
async def get_settings(ctx: AppContext = Depends(get_ctx)) -> dict:
    return await settings_store.load(ctx.db)


@router.put("/settings")
async def put_settings(body: SettingsModel, ctx: AppContext = Depends(get_ctx)) -> dict:
    if body.schedule.window_start == body.schedule.window_end:
        raise validation("开始时间与结束时间不能相同", {"schedule.window_end": "开始时间与结束时间不能相同"})
    data = await settings_store.save(ctx.db, body)
    ctx.scheduler.poke()
    return data


@router.get("/settings/next-run")
async def preview_next_run(window_start: str = Query(...), window_end: str = Query(...),
                           weekdays: str = Query(...), ctx: AppContext = Depends(get_ctx)) -> dict:
    fields = {}
    for key, v in (("window_start", window_start), ("window_end", window_end)):
        if not _HHMM.match(v):
            fields[key] = "时间格式应为 HH:MM"
    days: list[int] = []
    try:
        days = sorted({int(x) for x in weekdays.split(",") if x.strip()})
    except ValueError:
        fields["weekdays"] = "星期应为 1–7 的数字，用逗号分隔"
    if "weekdays" not in fields and (not days or any(d < 1 or d > 7 for d in days)):
        fields["weekdays"] = "至少选择一天，取值为 1–7"
    if not fields and window_start == window_end:
        fields["window_end"] = "开始时间与结束时间不能相同"
    if fields:
        raise validation("参数不正确", fields)
    now = ctx.clock.now().astimezone(ctx.config.tz)
    at = next_run(now, window_start, window_end, days, await ctx.scheduler.triggered_owner())
    return {"next_run_at": out(at, ctx.config.tz) if at else None}
