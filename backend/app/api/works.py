"""作品接口。"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..context import AppContext
from ..errors import ApiError, not_found
from ..mediainfo import probe_file
from ..repo import page_of, run_to_api, work_to_api
from ..timeutil import to_db
from .deps import Paging, get_ctx, require_auth
from .media import image_response

router = APIRouter(dependencies=[Depends(require_auth)])
log = logging.getLogger(__name__)


class IdsBody(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)


class RetryBody(BaseModel):
    ids: list[int] = Field(max_length=100)


def _safe_path(ctx: AppContext, rel: str) -> Path | None:
    root = ctx.config.download_dir.resolve()
    p = (root / rel).resolve()
    if not p.is_relative_to(root) or p == root:
        return None
    return p


def _unlink(p: Path | None) -> None:
    if p is None:
        return
    try:
        p.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        log.warning("删除文件失败 %s: %s", p, e)


async def delete_work_files(ctx: AppContext, work) -> None:  # noqa: ANN001
    rows = await ctx.db.fetchall("SELECT rel_path FROM work_files WHERE work_id=?", (work["id"],))
    for r in rows:
        _unlink(_safe_path(ctx, r["rel_path"]))
    _unlink(ctx.config.covers_dir / work["aweme_id"])
    for p in ctx.config.tmp_dir.glob(f"{work['aweme_id']}_*"):
        _unlink(p)
    await ctx.db.execute("DELETE FROM work_files WHERE work_id=?", (work["id"],))


@router.get("/works")
async def list_works(
    subscription_id: int | None = None,
    type: Literal["video", "gallery", "live_photo"] | None = None,  # noqa: A002
    status: Literal["pending", "downloading", "completed", "failed", "deleted"] | None = None,
    q: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    downloaded_from: date | None = None,
    downloaded_to: date | None = None,
    run_id: int | None = None,
    sort: Literal["published_at", "downloaded_at", "size_bytes"] = "published_at",
    order: Literal["asc", "desc"] = "desc",
    paging: Paging = Depends(),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    tz = ctx.config.tz
    where, params = [], []
    if subscription_id is not None:
        where.append("subscription_id=?")
        params.append(subscription_id)
    if type is not None:
        where.append("type=?")
        params.append(type)
    if status is not None:
        where.append("status=?")
        params.append(status)
    else:
        where.append("status!='deleted'")
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(title LIKE ? ESCAPE '\\' OR author_name LIKE ? ESCAPE '\\')")
        params += [like, like]
    if published_from is not None:
        where.append("published_at >= ?")
        params.append(to_db(datetime.combine(published_from, time.min, tzinfo=tz)))
    if published_to is not None:
        where.append("published_at < ?")
        params.append(to_db(datetime.combine(published_to + timedelta(days=1), time.min, tzinfo=tz)))
    if downloaded_from is not None:
        where.append("downloaded_at >= ?")
        params.append(to_db(datetime.combine(downloaded_from, time.min, tzinfo=tz)))
    if downloaded_to is not None:
        where.append("downloaded_at < ?")
        params.append(to_db(datetime.combine(downloaded_to + timedelta(days=1), time.min, tzinfo=tz)))
    if run_id is not None:
        where.append("run_id=?")
        params.append(run_id)
    cond = " WHERE " + " AND ".join(where)
    total = await ctx.db.scalar(f"SELECT COUNT(*) FROM works{cond}", params)
    direction = "ASC" if order == "asc" else "DESC"
    rows = await ctx.db.fetchall(
        f"SELECT * FROM works{cond} ORDER BY {sort} IS NULL, {sort} {direction}, id {direction} LIMIT ? OFFSET ?",
        [*params, paging.page_size, paging.offset])
    return page_of([work_to_api(r, tz) for r in rows], total, paging.page, paging.page_size)


@router.get("/works/feed")
async def feed_works(
    subscription_id: int | None = None,
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    where = ["status='completed'"]
    params: list[object] = []
    if subscription_id is not None:
        where.append("subscription_id=?")
        params.append(subscription_id)
    cond = " WHERE " + " AND ".join(where)
    rows = await ctx.db.fetchall(
        f"SELECT id FROM works{cond} ORDER BY published_at IS NULL, published_at DESC, id DESC",
        params,
    )
    return {"ids": [r["id"] for r in rows]}


@router.get("/works/{work_id}")
async def get_work(work_id: int, ctx: AppContext = Depends(get_ctx)) -> dict:
    row = await ctx.db.fetchone("SELECT * FROM works WHERE id=?", (work_id,))
    if row is None:
        raise not_found("作品不存在")
    data = work_to_api(row, ctx.config.tz)
    files = []
    for f in await ctx.db.fetchall("SELECT * FROM work_files WHERE work_id=? ORDER BY idx", (work_id,)):
        p = _safe_path(ctx, f["rel_path"])
        exists = bool(p and p.is_file())
        width, height, codec = f["width"], f["height"], f["codec"]
        if exists and not f["probed"]:
            # 1.0.0 的旧文件：第一次查看详情时补读并保存；读不出也记为已读，留空
            info = await asyncio.to_thread(probe_file, p, f["mime"])
            width, height, codec = (info.width, info.height, info.codec) if info else (None, None, None)
            await ctx.db.execute(
                "UPDATE work_files SET width=?, height=?, codec=?, probed=1 "
                "WHERE work_id=? AND idx=? AND rel_path=? AND probed=0",
                (width, height, codec, work_id, f["idx"], f["rel_path"]))
        files.append({
            "index": f["idx"],
            "name": Path(f["rel_path"]).name,
            "mime": f["mime"],
            "size_bytes": f["size_bytes"],
            "url": f"/api/v1/works/{work_id}/files/{f['idx']}",
            "exists": exists,
            "width": width,
            "height": height,
            "codec": codec,
            "source": f["source"],
        })
    data["files"] = files
    return data


@router.post("/works/delete")
async def delete_works(body: IdsBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    succeeded, failed = [], []
    for wid in dict.fromkeys(body.ids):
        # 先用带状态条件的 UPDATE 抢占，成功后再删文件；worker 也只会把 pending 改为 downloading，二者互斥
        n = await ctx.db.execute_rc(
            "UPDATE works SET status='deleted', size_bytes=0, has_cover=0, redownload=0, error=NULL "
            "WHERE id=? AND status IN ('pending','completed','failed')", (wid,))
        w = await ctx.db.fetchone("SELECT * FROM works WHERE id=?", (wid,))
        if n:
            await delete_work_files(ctx, w)
            succeeded.append(wid)
        elif w is None:
            failed.append({"id": wid, "message": "作品不存在"})
        elif w["status"] == "deleted":
            failed.append({"id": wid, "message": "作品已删除"})
        else:
            failed.append({"id": wid, "message": "作品正在下载，无法删除"})
    return {"succeeded": succeeded, "failed": failed}


@router.post("/works/retry")
async def retry_works(body: RetryBody, ctx: AppContext = Depends(get_ctx)) -> dict:
    if not await ctx.cookies.has_enabled():
        raise ApiError(409, "cookie_missing", "没有已启用的抖音 Cookie，无法下载，请先在设置中添加或启用")
    succeeded, failed, works = [], [], []
    for wid in dict.fromkeys(body.ids):
        w = await ctx.db.fetchone("SELECT * FROM works WHERE id=?", (wid,))
        if w is None:
            failed.append({"id": wid, "message": "作品不存在"})
            continue
        if w["status"] == "pending":
            in_retry = await ctx.db.scalar(
                "SELECT COUNT(*) FROM run_items ri JOIN runs r ON r.id=ri.run_id "
                "WHERE ri.work_id=? AND r.scope='works' AND r.status IN ('queued','running') "
                "AND ri.status IN ('queued','running')", (wid,))
            if in_retry:
                failed.append({"id": wid, "message": "作品已在等待中的重试任务里"})
                continue
            # 不在任何未结束的重试任务中（例如重试任务被取消、订阅已停用或已删除）：保留原有的 redownload 标记
            succeeded.append(wid)
            works.append(w)
            continue
        if w["status"] == "downloading":
            failed.append({"id": wid, "message": "作品正在下载"})
            continue
        redownload = 1 if w["status"] == "completed" else 0
        await ctx.db.execute("UPDATE works SET status='pending', redownload=?, error=NULL WHERE id=?",
                             (redownload, wid))
        succeeded.append(wid)
        works.append(w)
    run = None
    if works:
        run_id = await ctx.worker.create_retry_run(works)
        row = await ctx.db.fetchone("SELECT * FROM runs WHERE id=?", (run_id,))
        run = run_to_api(row, ctx.config.tz)
    return {"succeeded": succeeded, "failed": failed, "run": run}


@router.get("/works/{work_id}/cover", response_model=None)
async def cover(work_id: int, request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    row = await ctx.db.fetchone("SELECT aweme_id, has_cover FROM works WHERE id=?", (work_id,))
    if row is None or not row["has_cover"]:
        raise not_found("没有封面")
    path = ctx.config.covers_dir / row["aweme_id"]
    if not path.is_file():
        raise not_found("没有封面")
    return image_response(path, request)


@router.get("/works/{work_id}/files/{index}", response_model=None)
async def work_file(work_id: int, index: int, download: int = Query(0, ge=0, le=1),
                    ctx: AppContext = Depends(get_ctx)) -> Response:
    row = await ctx.db.fetchone("SELECT * FROM work_files WHERE work_id=? AND idx=?", (work_id, index))
    if row is None:
        raise not_found("文件不存在")
    path = _safe_path(ctx, row["rel_path"])
    if path is None:
        raise not_found("文件路径无效")
    if not path.is_file():
        raise ApiError(404, "file_missing", "文件已不在磁盘上")
    return FileResponse(
        path,
        media_type=row["mime"],
        filename=path.name,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "private, max-age=0"},
    )
