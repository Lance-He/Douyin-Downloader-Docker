"""应用上下文：组装数据库、引擎、下载器、任务队列和调度器。"""

from __future__ import annotations

import asyncio
import logging
import shutil
from typing import Any, Callable

from .clock import Clock
from .config import Config
from .cookie import CookieService
from .db import MIGRATIONS, Database, MigrationError
from .engine import DouyinEngine, create_douyin_engine
from .fetcher import Fetcher
from .scheduler import Scheduler
from .security import LoginLimiter
from .worker import RunWorker

log = logging.getLogger("app")


class AppContext:
    def __init__(
        self,
        config: Config,
        *,
        engine: DouyinEngine | None = None,
        clock: Clock | None = None,
        disk_usage: Callable[[Any], Any] | None = None,
        fetcher: Fetcher | None = None,
        start_background: bool = True,
        start_scheduler: bool | None = None,
    ) -> None:
        self.config = config
        self.clock = clock or Clock()
        self.db = Database(config.db_path)
        self._engine = engine
        self.cookies = CookieService(self)
        self.limiter = LoginLimiter()
        self.fetcher = fetcher or Fetcher(config.tmp_dir, self.clock)
        self.disk_usage = disk_usage or shutil.disk_usage
        self.worker: RunWorker = RunWorker(self)
        self.scheduler = Scheduler(self)
        self.engine_lock = asyncio.Lock()
        self.start_background = start_background
        self.start_scheduler = start_background if start_scheduler is None else start_scheduler
        self.started = False

    @property
    def engine(self) -> DouyinEngine:
        if self._engine is None:
            self._engine = create_douyin_engine(self.config)
        return self._engine

    async def start(self) -> None:
        self.config.ensure_dirs()
        try:
            await self.db.open()
        except MigrationError as e:
            log.error("启动失败：%s", e)
            raise
        if self.db.migrated_from:
            log.info("数据库已从第 %s 版升级到第 %s 版，升级前的备份：%s", self.db.migrated_from, len(MIGRATIONS),
                     self.db.backup_path)
        await self.cookies.register_secret()
        await self.worker.recover()
        _ = self.engine  # 尽早导入上游，配置错误在启动时就暴露
        if self.start_background:
            self.worker.start()
        if self.start_scheduler:
            self.scheduler.start()
        self.started = True
        log.info("服务已启动：数据目录 %s，下载目录 %s，时区 %s",
                 self.config.data_dir, self.config.download_dir, self.config.tz_name)

    async def stop(self) -> None:
        if not self.started:
            return
        self.started = False
        await self.scheduler.stop()
        await self.worker.stop()
        try:
            if self._engine is not None:
                await self._engine.close()
        except Exception:  # noqa: BLE001
            pass
        await self.fetcher.close()
        await self.db.close()
        log.info("服务已停止")
