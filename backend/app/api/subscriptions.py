"""订阅接口。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import importer
from ..context import AppContext
from ..engine import EngineError, LinkError
from ..errors import ApiError, not_found, validation
from ..links import classify_line, profile_url, valid_sec_user_id
from ..repo import SUB_SELECT, page_of, sub_to_api
from ..timeutil import to_db
from .deps import Paging, get_ctx, require_auth
from .media import image_response
from .works import delete_work_files

router = APIRouter(dependencies=[Depends(require_auth)])
log = logging.getLogger(__name__)
MAX_LINES = 50


class BatchBody(BaseModel):
    text: str


class PatchBody(BaseModel):
    remark: str | None = Field(default=None, max_length=200)
    enabled: bool | None = None


@router.get("/subscriptions")
async def list_subscriptions(
    q: str | None = None,
    enabled: bool | None = None,
    sort: Literal["created_at", "nickname", "last_checked_at"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    paging: Paging = Depends(),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    where, params = [], []
    if q:
        where.append("(s.nickname LIKE ? ESCAPE '\\' OR s.remark LIKE ? ESCAPE '\\')")
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [like, like]
    if enabled is not None:
        where.append("s.enabled=?")
        params.append(1 if enabled else 0)
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    total = await ctx.db.scalar(f"SELECT COUNT(*) FROM subscriptions s{cond}", params)
    col = {"created_at": "s.created_at", "nickname": "s.nickname", "last_checked_at": "s.last_checked_at"}[sort]
    direction = "ASC" if order == "asc" else "DESC"
    rows = await ctx.db.fetchall(
        f"{SUB_SELECT}{cond} ORDER BY {col} IS NULL, {col} {direction}, s.id {direction} LIMIT ? OFFSET ?",
        [*params, paging.page_size, paging.offset])
    return page_of([sub_to_api(r, ctx.config.tz) for r in rows], total, paging.page, paging.page_size)


@router.get("/subscriptions/options")
async def subscription_options(ctx: AppContext = Depends(get_ctx)) -> list[dict]:
    rows = await ctx.db.fetchall("SELECT id, nickname, remark FROM subscriptions ORDER BY id")
    return [{"id": r["id"], "nickname": r["nickname"], "remark": r["remark"]} for r in rows]


SHORT_LIMIT = 50
RESOLVE_TIMEOUT = 15  # 单个短链接的解析上限（秒），只计算它自己实际解析的时间，不含排队
RESOLVE_CONCURRENCY = 3  # 与引擎内部的并发上限一致，排队在这里进行，不占单个超时
RESOLVE_TOTAL = 60  # 一次预览 / 批量添加里全部短链接的解析总上限（秒）
TOTAL_TIMEOUT_MSG = "解析用时过长，本次没有处理这一条，可重试"


class ImportPreviewBody(BaseModel):
    text: str


class ImportItem(BaseModel):
    sec_user_id: str
    nickname: str | None = None
    remark: str = ""
    enabled: bool = True


class ImportBody(BaseModel):
    items: list[ImportItem] = Field(min_length=1, max_length=importer.MAX_ITEMS)


async def _resolve_short(ctx: AppContext, link: str) -> tuple[str, str | None, str | None]:
    try:
        return "ok", await asyncio.wait_for(ctx.engine.resolve_link(link), RESOLVE_TIMEOUT), None
    except LinkError as e:
        return "invalid", None, e.message
    except EngineError as e:
        return "error", None, e.message
    except TimeoutError:
        return "error", None, "短链接解析超时，可重试"
    except Exception as e:  # noqa: BLE001
        log.warning("短链接解析异常：%s", type(e).__name__)
        return "error", None, "短链接解析失败，可重试"


async def insert_subscription(ctx: AppContext, tx, sec: str, nickname: str | None = None, remark: str = "",  # noqa: ANN001
                              enabled: bool = True) -> int:
    sid = await tx.execute(
        "INSERT INTO subscriptions(sec_user_id, nickname, remark, enabled, created_at) VALUES(?, ?, ?, ?, ?)",
        (sec, nickname or None, remark, 1 if enabled else 0, to_db(ctx.clock.now())))
    # 重新订阅：已有作品记录按作者重新关联
    await tx.execute("UPDATE works SET subscription_id=? WHERE subscription_id IS NULL AND author_sec_user_id=?",
                     (sid, sec))
    old = await tx.fetchone("SELECT folder FROM works WHERE subscription_id=? AND folder!='' LIMIT 1", (sid,))
    if old:
        await tx.execute("UPDATE subscriptions SET folder=? WHERE id=?", (old["folder"], sid))
    return sid


async def resolve_many(ctx: AppContext, links: list[str]) -> list[tuple[str, str | None, str | None]]:
    """并发解析多个短链接。单个超时只从它真正开始解析时算起；超过总上限还没解析完的标为 error（可重试）。"""
    if not links:
        return []
    sem = asyncio.Semaphore(RESOLVE_CONCURRENCY)

    async def one(link: str) -> tuple[str, str | None, str | None]:
        async with sem:
            return await _resolve_short(ctx, link)

    tasks = [asyncio.create_task(one(link)) for link in links]
    done, pending = await asyncio.wait(tasks, timeout=RESOLVE_TOTAL)
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    return [t.result() if t in done else ("error", None, TOTAL_TIMEOUT_MSG) for t in tasks]


@router.get("/subscriptions/export")
async def export_subscriptions(ctx: AppContext = Depends(get_ctx)) -> Response:
    rows = await ctx.db.fetchall("SELECT sec_user_id, nickname, remark, enabled FROM subscriptions ORDER BY id")
    data = importer.export_csv([(profile_url(r["sec_user_id"]), r["nickname"], r["remark"], bool(r["enabled"]))
                                for r in rows])
    day = ctx.clock.now().astimezone(ctx.config.tz).strftime("%Y%m%d")
    return Response(data, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="douyin-subscriptions-{day}.csv"',
        "Cache-Control": "no-store"})


@router.post("/subscriptions/import/preview")
async def import_preview(body: ImportPreviewBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    entries = importer.parse_text(body.text)
    kinds: list[tuple[str, str | None, str | None]] = []
    shorts: list[int] = []
    for i, en in enumerate(entries):
        if en.error:
            kinds.append(("invalid", None, en.error))
            continue
        kind, value = classify_line(en.link)
        if kind == "invalid":
            kinds.append(("invalid", None, value))
        elif kind == "full":
            kinds.append(("ok", value, None))
        else:
            kinds.append(("short", value, None))
            shorts.append(i)
    todo = shorts[:SHORT_LIMIT]
    resolved = await resolve_many(ctx, [kinds[i][1] or entries[i].link for i in todo])
    for i, res in zip(todo, resolved):
        kinds[i] = res
    for i in shorts[SHORT_LIMIT:]:
        kinds[i] = ("error", None, f"一次最多解析 {SHORT_LIMIT} 个短链接，超出的请分批导入或改用完整主页链接")

    secs = {k[1] for k in kinds if k[0] == "ok" and k[1]}
    existing: dict[str, Any] = {}
    if secs:
        for r in await ctx.db.fetchall(
                f"SELECT * FROM subscriptions WHERE sec_user_id IN ({','.join('?' * len(secs))})", list(secs)):
            existing[r["sec_user_id"]] = r
    counts = {"new": 0, "exists": 0, "duplicate": 0, "invalid": 0, "error": 0}
    seen: set[str] = set()
    items = []
    for en, (status, sec, message) in zip(entries, kinds):
        item = {"line": en.line, "input": en.input, "status": status, "sec_user_id": None, "url": None,
                "nickname": en.nickname, "remark": en.remark, "enabled": en.enabled, "subscription_id": None,
                "message": message}
        if status == "ok" and sec:
            item["sec_user_id"], item["url"] = sec, profile_url(sec)
            if sec in seen:
                item["status"], item["message"] = "duplicate", "与前面的行重复"
            elif sec in existing:
                ex = existing[sec]
                item.update(status="exists", nickname=ex["nickname"], remark=ex["remark"],
                            enabled=bool(ex["enabled"]), subscription_id=ex["id"],
                            message="已订阅，保留现有备注和启用状态")
            else:
                item["status"] = "new"
            seen.add(sec)
        counts[item["status"]] += 1
        items.append(item)
    return {"counts": counts, "items": items}


@router.post("/subscriptions/import")
async def import_subscriptions(body: ImportBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    results = []
    added = 0
    async with ctx.db.tx() as tx:
        seen: dict[str, int] = {}
        for it in body.items:
            sec = it.sec_user_id.strip()
            remark = it.remark or ""  # 预览时已规整；这里不再去空白，保证导出再导入内容不变
            if not valid_sec_user_id(sec):
                results.append({"sec_user_id": sec, "status": "invalid", "subscription_id": None,
                                "message": "主页标识无效"})
                continue
            if len(remark) > importer.REMARK_MAX:
                results.append({"sec_user_id": sec, "status": "invalid", "subscription_id": None,
                                "message": f"备注不能超过 {importer.REMARK_MAX} 字"})
                continue
            if sec in seen:
                results.append({"sec_user_id": sec, "status": "exists", "subscription_id": seen[sec],
                                "message": "与前面的项重复"})
                continue
            row = await tx.fetchone("SELECT id FROM subscriptions WHERE sec_user_id=?", (sec,))
            if row:
                seen[sec] = row["id"]
                results.append({"sec_user_id": sec, "status": "exists", "subscription_id": row["id"],
                                "message": "已订阅，保留现有备注和启用状态"})
                continue
            nickname = (it.nickname or "")[:importer.NICKNAME_MAX] or None
            sid = await insert_subscription(ctx, tx, sec, nickname, remark, it.enabled)
            seen[sec] = sid
            added += 1
            results.append({"sec_user_id": sec, "status": "added", "subscription_id": sid, "message": None})
    return {"added": added, "results": results}


@router.post("/subscriptions/batch")
async def batch_add(body: BatchBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    lines = [ln.strip() for ln in body.text.splitlines() if ln.strip()]
    if not lines:
        raise validation("请至少输入一条链接", {"text": "请至少输入一条链接"})
    if len(lines) > MAX_LINES:
        raise validation(f"一次最多添加 {MAX_LINES} 条", {"text": f"共 {len(lines)} 条，一次最多添加 {MAX_LINES} 条"})

    resolved: list[tuple[str, str | None, str | None]] = []
    shorts: list[int] = []
    for i, line in enumerate(lines):
        kind, value = classify_line(line)
        if kind == "invalid":
            resolved.append(("invalid", None, value))
        elif kind == "full":
            resolved.append(("ok", value, None))
        else:
            resolved.append(("error", None, None))
            shorts.append(i)
    for i, res in zip(shorts, await resolve_many(ctx, [classify_line(lines[i])[1] or lines[i] for i in shorts])):
        resolved[i] = res
    results = []
    added = 0
    seen: dict[str, int] = {}
    for line, (status, sec, message) in zip(lines, resolved):
        if status != "ok" or not sec:
            results.append({"line": line, "status": status, "subscription_id": None, "message": message})
            continue
        if sec in seen:
            results.append({"line": line, "status": "exists", "subscription_id": seen[sec], "message": "与前面的行重复"})
            continue
        row = await ctx.db.fetchone("SELECT id FROM subscriptions WHERE sec_user_id=?", (sec,))
        if row:
            seen[sec] = row["id"]
            results.append({"line": line, "status": "exists", "subscription_id": row["id"], "message": "已订阅"})
            continue
        async with ctx.db.tx() as tx:
            sid = await insert_subscription(ctx, tx, sec)
        seen[sec] = sid
        added += 1
        results.append({"line": line, "status": "added", "subscription_id": sid, "message": None})
    return {"added": added, "results": results}


async def _get_sub(ctx: AppContext, sub_id: int) -> dict:
    row = await ctx.db.fetchone(f"{SUB_SELECT} WHERE s.id=?", (sub_id,))
    if row is None:
        raise not_found("订阅不存在")
    return sub_to_api(row, ctx.config.tz)


@router.get("/subscriptions/{sub_id}")
async def get_subscription(sub_id: int, ctx: AppContext = Depends(get_ctx)) -> dict:
    return await _get_sub(ctx, sub_id)


@router.patch("/subscriptions/{sub_id}")
async def patch_subscription(sub_id: int, body: PatchBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    await _get_sub(ctx, sub_id)
    if body.remark is not None:
        await ctx.db.execute("UPDATE subscriptions SET remark=? WHERE id=?", (body.remark.strip(), sub_id))
    if body.enabled is not None:
        await ctx.db.execute("UPDATE subscriptions SET enabled=? WHERE id=?", (1 if body.enabled else 0, sub_id))
    return await _get_sub(ctx, sub_id)


@router.delete("/subscriptions/{sub_id}", status_code=204)
async def delete_subscription(sub_id: int, delete_files: bool = Query(False),
                              ctx: AppContext = Depends(get_ctx)) -> Response:
    await _get_sub(ctx, sub_id)
    if ctx.worker.processing_subscription() == sub_id:
        raise ApiError(409, "busy", "该订阅正在处理中，请等任务处理完这个博主或取消任务后再删除")
    if delete_files:
        works = await ctx.db.fetchall("SELECT * FROM works WHERE subscription_id=?", (sub_id,))
        if any(w["status"] == "downloading" for w in works):
            raise ApiError(409, "busy", "该订阅有作品正在下载，请稍后再删除")
        folders = set()
        for w in works:
            folders.add(w["folder"])
            await delete_work_files(ctx, w)
        await ctx.db.execute("DELETE FROM works WHERE subscription_id=?", (sub_id,))
        for folder in folders:
            try:
                (ctx.config.download_dir / folder).rmdir()  # 只删空目录
            except OSError:
                pass
    else:
        await ctx.db.execute("UPDATE works SET subscription_id=NULL WHERE subscription_id=?", (sub_id,))
    await ctx.db.execute("DELETE FROM subscriptions WHERE id=?", (sub_id,))
    try:
        (ctx.config.avatars_dir / str(sub_id)).unlink()
    except FileNotFoundError:
        pass
    return Response(status_code=204)


@router.get("/subscriptions/{sub_id}/avatar", response_model=None)
async def avatar(sub_id: int, request: Request, ctx: AppContext = Depends(get_ctx)) -> FileResponse | Response:
    row = await ctx.db.fetchone("SELECT has_avatar FROM subscriptions WHERE id=?", (sub_id,))
    path = ctx.config.avatars_dir / str(sub_id)
    if row is None or not path.is_file():
        raise not_found("没有头像")
    return image_response(path, request)

