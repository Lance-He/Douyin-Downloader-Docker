from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from app.clock import Clock


class FakeClock(Clock):
    """可控时钟：sleep 只推进时间，不真的等待。"""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 12, 29, 4, 0, tzinfo=UTC)
        self._mono = 10_000.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._mono

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.advance(seconds)
        await asyncio.sleep(0)

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)
        self._mono += seconds

    def set(self, dt: datetime) -> None:
        self._mono += max((dt - self._now).total_seconds(), 0)
        self._now = dt.astimezone(UTC)
