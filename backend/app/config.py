"""运行配置，全部来自环境变量。"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger(__name__)

DEFAULT_TZ = "Asia/Shanghai"
_BACKEND_DIR = Path(__file__).resolve().parent.parent


def _load_tz(name: str) -> tuple[str, ZoneInfo]:
    try:
        return name, ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        log.warning("时区 %s 无效，改用 %s", name, DEFAULT_TZ)
        return DEFAULT_TZ, ZoneInfo(DEFAULT_TZ)


@dataclass
class Config:
    data_dir: Path
    download_dir: Path
    port: int = 5555
    static_dir: Path | None = None
    tz_name: str = DEFAULT_TZ
    upstream_dir: Path = field(default_factory=lambda: _BACKEND_DIR.parent / "TikTokDownloader")
    dev: bool = False

    def __post_init__(self) -> None:
        self.tz_name, self.tz = _load_tz(self.tz_name)

    @classmethod
    def from_env(cls) -> "Config":
        env = os.environ
        static = env.get("STATIC_DIR")
        return cls(
            data_dir=Path(env.get("DATA_DIR", "/data")),
            download_dir=Path(env.get("DOWNLOAD_DIR", "/downloads")),
            port=int(env.get("PORT", "5555")),
            static_dir=Path(static) if static else None,
            tz_name=env.get("TZ") or DEFAULT_TZ,
            upstream_dir=Path(env.get("UPSTREAM_DIR", str(_BACKEND_DIR.parent / "TikTokDownloader"))),
            dev=env.get("APP_DEV", "") in ("1", "true", "yes"),
        )

    # 目录 ------------------------------------------------------------
    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def avatars_dir(self) -> Path:
        return self.data_dir / "avatars"

    @property
    def covers_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def engine_dir(self) -> Path:
        # 上游工作目录。DATA_DIR 下不能有名为 Cache 的目录（会被上游移走）
        return self.data_dir / "engine"

    @property
    def tmp_dir(self) -> Path:
        return self.download_dir / ".tmp"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.avatars_dir, self.covers_dir, self.engine_dir,
                  self.download_dir, self.tmp_dir):
            p.mkdir(parents=True, exist_ok=True)
