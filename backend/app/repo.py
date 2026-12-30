"""数据库行到接口对象的转换，以及几个通用查询。"""

from __future__ import annotations

import logging
from datetime import tzinfo
from typing import TYPE_CHECKING, Any

from .links import profile_url
from .redact import redactor
from .timeutil import out, to_db

if TYPE_CHECKING:
    from .db import Database

log = logging.getLogger("app.run")

FINISHED = ("completed", "partial", "failed", "cancelled", "interrupted")
ACTIVE = ("queued", "running")
KEEP_RUNS = 100


def run_to_api(row: Any, tz: tzinfo, live: dict | None = None) -> dict:
    bytes_downloaded = row["bytes_downloaded"]
    if live and live.get("bytes") is not None:
        bytes_downloaded = max(bytes_downloaded, live["bytes"])
    return {
        "id": row["id"],
        "trigger": row["trigger"],
        "status": row["status"],
        "cancelling": bool(row["cancel_requested"]) and row["status"] in ACTIVE,
        "reason": row["reason"],
        "message": row["message"],
        "subscriptions_total": row["subscriptions_total"],
        "subscriptions_done": row["subscriptions_done"],
        "works_found": row["works_found"],
        "works_completed": row["works_completed"],
        "works_failed": row["works_failed"],
        "bytes_downloaded": bytes_downloaded,
        "created_at": out(row["created_at"], tz),
        "started_at": out(row["started_at"], tz),
        "finished_at": out(row["finished_at"], tz),
    }


def work_to_api(row: Any, tz: tzinfo) -> dict:
    return {
        "id": row["id"],
        "aweme_id": row["aweme_id"],
        "subscription_id": row["subscription_id"],
        "author_name": row["author_name"],
        "title": row["title"],
        "type": row["type"],
        "status": row["status"],
        "published_at": out(row["published_at"], tz),
        "downloaded_at": out(row["downloaded_at"], tz),
        "duration": row["duration"],
        "file_count": row["file_count"],
        "size_bytes": row["size_bytes"],
        "cover_url": f"/api/v1/works/{row['id']}/cover" if row["has_cover"] else None,
        "share_url": row["share_url"],
        "error": row["error"],
    }


SUB_SELECT = """
SELECT s.*,
  COALESCE(c.completed, 0) AS c_completed,
  COALESCE(c.pending, 0) AS c_pending,
  COALESCE(c.failed, 0) AS c_failed,
  COALESCE(c.size, 0) AS c_size
FROM subscriptions s
LEFT JOIN (
  SELECT subscription_id,
    SUM(status='completed') AS completed,
    SUM(status IN ('pending','downloading')) AS pending,
    SUM(status='failed') AS failed,
    SUM(CASE WHEN status!='deleted' THEN size_bytes ELSE 0 END) AS size
  FROM works WHERE subscription_id IS NOT NULL GROUP BY subscription_id
) c ON c.subscription_id = s.id
"""


def sub_state(row: Any) -> str:
    if row["backfill_done"]:
        return "synced"
    # 首次任务中途取消时 last_checked_at 仍为空，但已有作品入库，也算“历史未下完”
    if row["last_checked_at"] or row["c_completed"] or row["c_pending"] or row["c_failed"]:
        return "backfilling"
    return "pending"


def sub_to_api(row: Any, tz: tzinfo) -> dict:
    return {
        "id": row["id"],
        "sec_user_id": row["sec_user_id"],
        "url": profile_url(row["sec_user_id"]),
        "uid": row["uid"],
        "nickname": row["nickname"],
        "avatar_url": f"/api/v1/subscriptions/{row['id']}/avatar" if row["has_avatar"] else None,
        "remark": row["remark"],
        "enabled": bool(row["enabled"]),
        "state": sub_state(row),
        "remote_count": row["remote_count"],
        "counts": {"completed": row["c_completed"], "pending": row["c_pending"], "failed": row["c_failed"]},
        "size_bytes": row["c_size"],
        "last_checked_at": out(row["last_checked_at"], tz),
        "last_error": row["last_error"],
        "created_at": out(row["created_at"], tz),
    }


def sub_display_name(row: Any) -> str:
    return row["nickname"] or row["remark"] or sub_link_tail(row["sec_user_id"])


def sub_link_tail(sec_user_id: str) -> str:
    return f"主页链接末 6 位 {sec_user_id[-6:]}"


def sub_log_name(row: Any) -> str:
    """日志中的博主名：昵称，没有则备注，再没有则主页链接末 6 位。"""
    return sub_display_name(row)


async def add_run_log(db: "Database", run_id: int, level: str, message: str, now: Any) -> None:
    message = redactor.redact(message)
    getattr(log, "warning" if level == "warning" else level)("任务 #%s: %s", run_id, message)
    await db.execute("INSERT INTO run_logs(run_id, time, level, message) VALUES(?,?,?,?)",
                     (run_id, to_db(now), level, message))


async def prune_runs(db: "Database") -> None:
    await db.execute(
        f"DELETE FROM runs WHERE status IN {FINISHED!r} AND id NOT IN "
        f"(SELECT id FROM runs ORDER BY id DESC LIMIT {KEEP_RUNS})"
    )


def page_of(items: list, total: int, page: int, page_size: int) -> dict:
    return {"items": items, "total": total, "page": page, "page_size": page_size}
