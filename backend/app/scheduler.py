"""定时调度：每 20 秒检查一次，时段内且本时段未触发过就创建一次全量任务。

时段只约束启动时刻；支持跨零点，时段归属于开始那天，星期也按开始那天判断。
“已触发”标记（归属日）持久化，重启不会重复触发。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, time, timedelta, tzinfo
from typing import TYPE_CHECKING

from . import settings_store

if TYPE_CHECKING:
    from .context import AppContext

log = logging.getLogger("app.scheduler")

STATE_KEY = "schedule_state"
INTERVAL = 20


def _parse(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m))


def _bounds(d: date, start: time, end: time, tz: tzinfo) -> tuple[datetime, datetime]:
    s = datetime.combine(d, start, tzinfo=tz)
    e_day = d if end > start else d + timedelta(days=1)
    return s, datetime.combine(e_day, end, tzinfo=tz)


def window_owner(now: datetime, start: str, end: str, weekdays: list[int]) -> date | None:
    """now 所在时段的归属日（开始那天）；不在任何有效时段内返回 None。"""
    st, en = _parse(start), _parse(end)
    if st == en:
        return None
    tz = now.tzinfo
    assert tz is not None
    today = now.date()
    for d in (today, today - timedelta(days=1)):
        s, e = _bounds(d, st, en, tz)
        if d.isoweekday() in weekdays and s <= now < e:
            return d
    return None


def next_run(now: datetime, start: str, end: str, weekdays: list[int], triggered: str | None) -> datetime | None:
    st, en = _parse(start), _parse(end)
    if st == en or not weekdays:
        return None
    owner = window_owner(now, start, end, weekdays)
    if owner is not None and owner.isoformat() != triggered:
        return now
    tz = now.tzinfo
    assert tz is not None
    for i in range(0, 9):
        d = now.date() + timedelta(days=i)
        s, _ = _bounds(d, st, en, tz)
        if s > now and d.isoweekday() in weekdays:
            return s
    return None


class Scheduler:
    def __init__(self, ctx: "AppContext", interval: float = INTERVAL) -> None:
        self.ctx = ctx
        self.interval = interval
        self._task: asyncio.Task | None = None
        self._poke = asyncio.Event()
        self._lock = asyncio.Lock()

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def poke(self) -> None:
        """设置或 Cookie 变化后立即检查一次。"""
        self._poke.set()

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("调度检查失败")
            try:
                await asyncio.wait_for(self._poke.wait(), self.interval)
            except TimeoutError:
                pass
            self._poke.clear()

    async def paused_reason(self) -> str | None:
        status = await self.ctx.cookies.status()
        if status == "missing":
            return "cookie_missing"
        if status == "invalid":
            return "cookie_invalid"
        return None

    async def triggered_owner(self) -> str | None:
        state = await self.ctx.db.kv_get(STATE_KEY, {}) or {}
        return state.get("last_window")

    async def tick(self) -> int | None:
        """检查一次；创建（或复用）了任务时返回任务 id。"""
        async with self._lock:
            s = (await settings_store.load(self.ctx.db))["schedule"]
            if not s["enabled"]:
                return None
            if await self.paused_reason():
                return None
            now = self.ctx.clock.now().astimezone(self.ctx.config.tz)
            owner = window_owner(now, s["window_start"], s["window_end"], s["weekdays"])
            if owner is None or owner.isoformat() == await self.triggered_owner():
                return None
            await self.ctx.db.kv_set(STATE_KEY, {"last_window": owner.isoformat()})
            run_id, created = await self.ctx.worker.create_full_run("schedule")
            log.info("定时任务触发（时段归属 %s），任务 #%s%s", owner, run_id, "" if created else "（已有任务，复用）")
            return run_id

    async def next_run_at(self) -> datetime | None:
        s = (await settings_store.load(self.ctx.db))["schedule"]
        if not s["enabled"]:
            return None
        now = self.ctx.clock.now().astimezone(self.ctx.config.tz)
        return next_run(now, s["window_start"], s["window_end"], s["weekdays"], await self.triggered_owner())
