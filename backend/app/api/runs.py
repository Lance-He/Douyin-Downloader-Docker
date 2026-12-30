"""任务接口。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..context import AppContext
from ..errors import ApiError, not_found, validation
from ..repo import page_of, run_to_api
from ..timeutil import out
from .deps import Paging, get_ctx, require_auth

router = APIRouter(dependencies=[Depends(require_auth)])

RunStatus = Literal["queued", "running", "completed", "partial", "failed", "cancelled", "interrupted"]


class CreateRunBody(BaseModel):
    subscription_ids: list[int] | None = Field(default=None, max_length=1000)


async def _run(ctx: AppContext, run_id: int) -> dict:
    row = await ctx.db.fetchone("SELECT * FROM runs WHERE id=?", (run_id,))
    if row is None:
        raise not_found("任务不存在")
    return run_to_api(row, ctx.config.tz, ctx.worker.live(run_id))


@router.get("/runs")
async def list_runs(status: RunStatus | None = None, paging: Paging = Depends(),
                    ctx: AppContext = Depends(get_ctx)) -> dict:
    cond, params = ("", []) if status is None else (" WHERE status=?", [status])
    total = await ctx.db.scalar(f"SELECT COUNT(*) FROM runs{cond}", params)
    rows = await ctx.db.fetchall(f"SELECT * FROM runs{cond} ORDER BY id DESC LIMIT ? OFFSET ?",
                                 [*params, paging.page_size, paging.offset])
    tz = ctx.config.tz
    return page_of([run_to_api(r, tz, ctx.worker.live(r["id"])) for r in rows], total, paging.page,
                   paging.page_size)


@router.post("/runs", status_code=201)
async def create_run(body: CreateRunBody | None = Body(default=None), ctx: AppContext = Depends(get_ctx)):  # noqa: ANN201
    if not await ctx.cookies.has_enabled():
        raise ApiError(409, "cookie_missing", "没有已启用的抖音 Cookie，无法下载，请先在设置中添加或启用")
    ids = body.subscription_ids if body else None
    if ids is None:
        run_id, created = await ctx.worker.create_full_run("manual")
        data = await _run(ctx, run_id)
        return data if created else JSONResponse(data, status_code=200)
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise validation("请至少选择一个订阅", {"subscription_ids": "请至少选择一个订阅"})
    found = {r["id"] for r in await ctx.db.fetchall(
        f"SELECT id FROM subscriptions WHERE id IN ({','.join('?' * len(ids))})", ids)}
    missing = [i for i in ids if i not in found]
    if missing:
        raise validation("订阅不存在", {"subscription_ids": f"订阅不存在：{', '.join(map(str, missing))}"})
    run_id = await ctx.worker.create_subs_run(ids)
    return await _run(ctx, run_id)


@router.get("/runs/{run_id}")
async def get_run(run_id: int, ctx: AppContext = Depends(get_ctx)) -> dict:
    data = await _run(ctx, run_id)
    items = await ctx.db.fetchall("SELECT * FROM run_items WHERE run_id=? ORDER BY id", (run_id,))
    p = ctx.worker.progress if ctx.worker.progress and ctx.worker.progress.run_id == run_id else None
    data["current_subscription"] = dict(p.current_subscription) if p and p.current_subscription else None
    data["speed_bps"] = p.speed(ctx.clock.monotonic()) if p else 0
    data["active_files"] = [
        {"work_id": a.work_id, "title": a.title, "file_index": a.file_index, "file_count": a.file_count,
         "downloaded": a.downloaded, "total": a.total, "attempt": a.attempt}
        for a in list(p.active.values())
    ] if p else []
    data["items"] = [
        {"subscription_id": i["subscription_id"], "work_id": i["work_id"], "name": i["name"], "status": i["status"],
         "completed": i["completed"], "failed": i["failed"], "error": i["error"]}
        for i in items
    ]
    return data


@router.post("/runs/{run_id}/cancel", status_code=202)
async def cancel_run(run_id: int, ctx: AppContext = Depends(get_ctx)) -> dict:
    await ctx.worker.cancel(run_id)
    return await _run(ctx, run_id)


@router.get("/runs/{run_id}/logs")
async def run_logs(run_id: int, after: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=500),
                   ctx: AppContext = Depends(get_ctx)) -> dict:
    await _run(ctx, run_id)
    rows = await ctx.db.fetchall(
        "SELECT * FROM run_logs WHERE run_id=? AND id>? ORDER BY id LIMIT ?", (run_id, after, limit + 1))
    has_more = len(rows) > limit
    rows = rows[:limit]
    tz = ctx.config.tz
    items = [{"id": r["id"], "time": out(r["time"], tz), "level": r["level"], "message": r["message"]} for r in rows]
    return {"items": items, "last_id": items[-1]["id"] if items else after, "has_more": has_more}
