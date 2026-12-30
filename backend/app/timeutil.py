"""时间格式：库中存 UTC ISO 文本，接口输出带服务器时区偏移的 ISO 8601。"""

from __future__ import annotations

from datetime import UTC, datetime, tzinfo


def to_db(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def from_db(s: str | None) -> datetime | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def out(s: str | datetime | None, tz: tzinfo) -> str | None:
    dt = from_db(s) if isinstance(s, str) or s is None else s
    if dt is None:
        return None
    return dt.astimezone(tz).isoformat(timespec="seconds")
