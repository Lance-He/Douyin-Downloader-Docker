"""用户设置（定时、下载参数），存于 kv。"""

from __future__ import annotations

import copy
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

KV_KEY = "settings"
GIB = 1024**3

DEFAULTS: dict[str, Any] = {
    "schedule": {"enabled": False, "window_start": "01:00", "window_end": "06:00",
                 "weekdays": [1, 2, 3, 4, 5, 6, 7]},
    "download": {"concurrency": 3, "min_free_gb": 10, "original_quality": True},
}

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ScheduleModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    window_start: str
    window_end: str
    weekdays: list[int]

    @field_validator("window_start", "window_end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("时间格式应为 HH:MM")
        return v

    @field_validator("weekdays")
    @classmethod
    def _weekdays(cls, v: list[int]) -> list[int]:
        if not v:
            raise ValueError("至少选择一天")
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("星期取值为 1–7")
        return sorted(set(v))


class DownloadModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concurrency: int = Field(ge=1, le=4)
    min_free_gb: int = Field(ge=1, le=1000)
    original_quality: bool = True


class SettingsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schedule: ScheduleModel
    download: DownloadModel


async def load(db) -> dict[str, Any]:  # noqa: ANN001
    data = await db.kv_get(KV_KEY)
    result = copy.deepcopy(DEFAULTS)
    if isinstance(data, dict):
        for section in result:
            if isinstance(data.get(section), dict):
                result[section].update(data[section])
    return result


async def save(db, settings: SettingsModel) -> dict[str, Any]:  # noqa: ANN001
    data = settings.model_dump()
    await db.kv_set(KV_KEY, data)
    return data
