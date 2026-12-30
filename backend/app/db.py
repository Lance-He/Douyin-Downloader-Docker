"""SQLite（WAL）访问与迁移。

只用一个 aiosqlite 连接（autocommit）。需要原子性的多条写入用 ``tx()``，
它持有一把 asyncio 锁并显式 BEGIN IMMEDIATE / COMMIT。
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterable

import aiosqlite

MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE IF NOT EXISTS kv (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    );
    CREATE TABLE subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sec_user_id TEXT NOT NULL UNIQUE,
        uid TEXT,
        nickname TEXT,
        avatar_url TEXT,
        has_avatar INTEGER NOT NULL DEFAULT 0,
        remark TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1,
        folder TEXT,
        remote_count INTEGER,
        backfill_done INTEGER NOT NULL DEFAULT 0,
        synced_until TEXT,
        last_checked_at TEXT,
        last_error TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE works (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        aweme_id TEXT NOT NULL UNIQUE,
        subscription_id INTEGER REFERENCES subscriptions(id) ON DELETE SET NULL,
        author_sec_user_id TEXT,
        author_name TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '',
        type TEXT NOT NULL,
        published_at TEXT NOT NULL,
        duration INTEGER,
        share_url TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL,
        folder TEXT NOT NULL,
        redownload INTEGER NOT NULL DEFAULT 0,
        file_count INTEGER NOT NULL DEFAULT 0,
        size_bytes INTEGER NOT NULL DEFAULT 0,
        error TEXT,
        has_cover INTEGER NOT NULL DEFAULT 0,
        downloaded_at TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX works_sub_status ON works(subscription_id, status);
    CREATE INDEX works_status ON works(status);
    CREATE INDEX works_published ON works(published_at);
    CREATE INDEX works_author_sec ON works(author_sec_user_id);
    CREATE TABLE work_files (
        work_id INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
        idx INTEGER NOT NULL,
        rel_path TEXT NOT NULL,
        mime TEXT NOT NULL,
        size_bytes INTEGER NOT NULL,
        UNIQUE(work_id, idx)
    );
    CREATE TABLE runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trigger TEXT NOT NULL,
        status TEXT NOT NULL,
        scope TEXT NOT NULL,
        reason TEXT,
        message TEXT,
        cancel_requested INTEGER NOT NULL DEFAULT 0,
        needs_resume INTEGER NOT NULL DEFAULT 0,
        subscriptions_total INTEGER NOT NULL DEFAULT 0,
        subscriptions_done INTEGER NOT NULL DEFAULT 0,
        works_found INTEGER NOT NULL DEFAULT 0,
        works_completed INTEGER NOT NULL DEFAULT 0,
        works_failed INTEGER NOT NULL DEFAULT 0,
        bytes_downloaded INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT
    );
    CREATE INDEX runs_status ON runs(status);
    CREATE TABLE run_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        subscription_id INTEGER,
        work_id INTEGER,
        name TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'queued',
        completed INTEGER NOT NULL DEFAULT 0,
        failed INTEGER NOT NULL DEFAULT 0,
        error TEXT
    );
    CREATE INDEX run_items_run ON run_items(run_id, id);
    CREATE TABLE run_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        time TEXT NOT NULL,
        level TEXT NOT NULL,
        message TEXT NOT NULL
    );
    CREATE INDEX run_logs_run ON run_logs(run_id, id);
    """,
    # v2（1.1.0）：多 Cookie、作品记录下载任务、文件宽高编码。见 _migrate_v2
    "python:v2",
]

COOKIE_STATUSES = ("unverified", "valid", "invalid")
BACKUP_DIR_NAME = "backup"


class MigrationError(RuntimeError):
    """迁移或迁移前备份失败。message 为中文原因，启动时直接输出。"""


async def _migrate_v2(tx: "Tx") -> None:
    await tx.execute("""
        CREATE TABLE cookies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            value TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            position INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'unverified',
            message TEXT,
            cooldown_until TEXT,
            updated_at TEXT NOT NULL,
            checked_at TEXT,
            last_used_at TEXT,
            created_at TEXT NOT NULL
        )""")
    await tx.execute("ALTER TABLE works ADD COLUMN run_id INTEGER")
    await tx.execute("CREATE INDEX works_run ON works(run_id)")
    await tx.execute("CREATE INDEX works_downloaded ON works(downloaded_at)")
    for col in ("width INTEGER", "height INTEGER", "codec TEXT", "source TEXT",
                # 是否已读过宽高编码（读不出时也置 1，避免每次查看详情都重新解析）
                "probed INTEGER NOT NULL DEFAULT 0"):
        await tx.execute(f"ALTER TABLE work_files ADD COLUMN {col}")

    # kv.douyin_cookie -> cookies 第一条
    row = await tx.fetchone("SELECT value FROM kv WHERE key='douyin_cookie'")
    if row is not None:
        try:
            data = json.loads(row["value"])
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("value"), str) and data["value"].strip():
            status = data.get("status") if data.get("status") in COOKIE_STATUSES else "unverified"
            updated = data.get("updated_at") or _utc_now()
            await tx.execute(
                "INSERT INTO cookies(name, value, enabled, position, status, message, updated_at, checked_at, "
                "created_at) VALUES(?, ?, 1, 1, ?, ?, ?, ?, ?)",
                ("默认 Cookie", data["value"], status, data.get("message"), updated, data.get("checked_at"),
                 updated))
        await tx.execute("DELETE FROM kv WHERE key='douyin_cookie'")

    # 旧作品按 downloaded_at 落在哪个任务的起止时间内回填 run_id（任务串行）；找不到留空
    await tx.execute("""
        UPDATE works SET run_id = (
            SELECT r.id FROM runs r
            WHERE r.started_at IS NOT NULL AND r.started_at <= works.downloaded_at
              AND (r.finished_at IS NULL OR r.finished_at >= works.downloaded_at)
            ORDER BY r.started_at DESC, r.id DESC LIMIT 1)
        WHERE downloaded_at IS NOT NULL""")


PY_MIGRATIONS = {"python:v2": _migrate_v2}


def _utc_now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path, backup_dir: Path | None = None) -> None:
        self.path = path
        self.backup_dir = backup_dir or path.parent / BACKUP_DIR_NAME
        self.conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()
        self.migrated_from: int | None = None  # 本次启动执行了迁移时，记录迁移前的版本
        self.backup_path: Path | None = None

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        if new:
            # 先以 0600 创建文件，避免 Cookie 明文所在的库被其他用户读取
            fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
        self.conn = await aiosqlite.connect(self.path, isolation_level=None)
        self.conn.row_factory = aiosqlite.Row
        try:
            await self.conn.execute("PRAGMA journal_mode=WAL")
            await self.conn.execute("PRAGMA foreign_keys=ON")
            await self.conn.execute("PRAGMA busy_timeout=5000")
            await self.conn.execute("PRAGMA synchronous=NORMAL")
            # 删除、更换的 Cookie 不在数据库文件的空闲页里留下原文
            await self.conn.execute("PRAGMA secure_delete=ON")
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
            await self._migrate()
        except BaseException:
            await self.close()
            raise

    async def close(self) -> None:
        if self.conn is not None:
            await self.conn.close()
            self.conn = None

    async def _migrate(self) -> None:
        assert self.conn
        await self.conn.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        row = await self.fetchone("SELECT value FROM kv WHERE key='schema_version'")
        version = json.loads(row["value"]) if row else 0
        if version > len(MIGRATIONS):
            raise MigrationError(f"数据库版本（{version}）比程序支持的版本（{len(MIGRATIONS)}）新，"
                                 "请使用更新版本的程序，不能降级")
        if version >= len(MIGRATIONS):
            return
        if version > 0:
            await self._backup(version)
            self.migrated_from = version
        for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
            async with self._lock:
                await self.conn.execute("BEGIN IMMEDIATE")
                try:
                    if script in PY_MIGRATIONS:
                        await PY_MIGRATIONS[script](Tx(self.conn))
                    else:
                        for stmt in _split_sql(script):
                            if stmt.startswith("CREATE TABLE IF NOT EXISTS kv"):
                                continue
                            await self.conn.execute(stmt)
                    await self.conn.execute(
                        "INSERT INTO kv(key, value) VALUES('schema_version', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (json.dumps(i),),
                    )
                    await self.conn.execute("COMMIT")
                except BaseException as e:
                    await self.conn.execute("ROLLBACK")
                    if isinstance(e, Exception) and not isinstance(e, MigrationError):
                        raise MigrationError(f"数据库升级到第 {i} 版失败，已回滚，数据保持原样："
                                             f"{type(e).__name__}: {e}") from e
                    raise
        if self.migrated_from:
            # 1.0.0 更换 Cookie 时旧值可能留在空闲页里：迁移后整理一次（备份里仍有，按设计保留）
            async with self._lock:
                try:
                    await self.conn.execute("VACUUM")
                except Exception:  # noqa: BLE001  整理失败不影响使用
                    pass
            await self.checkpoint()

    async def _backup(self, version: int) -> None:
        """迁移前用 VACUUM INTO 备份到 backup/，权限 0600，只留最近一份。失败则中止。"""
        assert self.conn
        d = self.backup_dir
        stamp = _utc_now().replace(":", "").replace("-", "").replace("+0000", "Z")
        target = d / f"app-v{version}-{stamp}.db"
        partial = d / (target.name + ".partial")
        try:
            d.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(d, 0o700)
            except OSError:
                pass
            if partial.exists():
                partial.unlink()
            # VACUUM INTO 要求目标不存在或为空文件；先以 0600 建空文件，避免备份短暂可被其他用户读取
            fd = os.open(partial, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
            os.close(fd)
            await self.conn.execute("VACUUM INTO ?", (str(partial),))
            try:
                os.chmod(partial, 0o600)
            except OSError:
                pass
            os.replace(partial, target)
        except Exception as e:  # noqa: BLE001
            try:
                partial.unlink()
            except OSError:
                pass
            reason = getattr(e, "strerror", None) or str(e) or type(e).__name__
            raise MigrationError(f"升级数据库前备份失败，已停止启动，数据未改动：{reason}。"
                                 f"请检查 {d} 的剩余空间和写入权限") from e
        for old in [*d.glob("app-v*.db"), *d.glob("app-v*.db.partial")]:
            if old != target:
                try:
                    old.unlink()
                except OSError:
                    pass
        self.backup_path = target

    async def checkpoint(self) -> None:
        """把 WAL 写回主库并截断，避免删除的内容留在 -wal 文件里。"""
        assert self.conn
        async with self._lock:
            try:
                await self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:  # noqa: BLE001
                pass

    # 基础操作 ---------------------------------------------------------
    async def fetchone(self, sql: str, params: Iterable[Any] = ()) -> aiosqlite.Row | None:
        assert self.conn
        async with self.conn.execute(sql, tuple(params)) as cur:
            return await cur.fetchone()

    async def fetchall(self, sql: str, params: Iterable[Any] = ()) -> list[aiosqlite.Row]:
        assert self.conn
        async with self.conn.execute(sql, tuple(params)) as cur:
            return list(await cur.fetchall())

    async def scalar(self, sql: str, params: Iterable[Any] = ()) -> Any:
        row = await self.fetchone(sql, params)
        return row[0] if row else None

    async def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        """执行一条写语句，返回 lastrowid。"""
        assert self.conn
        async with self._lock:
            async with self.conn.execute(sql, tuple(params)) as cur:
                return cur.lastrowid or 0

    async def execute_rc(self, sql: str, params: Iterable[Any] = ()) -> int:
        """执行一条写语句，返回影响的行数。"""
        assert self.conn
        async with self._lock:
            async with self.conn.execute(sql, tuple(params)) as cur:
                return cur.rowcount

    @asynccontextmanager
    async def tx(self) -> AsyncIterator["Tx"]:
        assert self.conn
        async with self._lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield Tx(self.conn)
            except BaseException:
                await self.conn.execute("ROLLBACK")
                raise
            else:
                await self.conn.execute("COMMIT")

    # kv ----------------------------------------------------------------
    async def kv_get(self, key: str, default: Any = None) -> Any:
        row = await self.fetchone("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    async def kv_set(self, key: str, value: Any) -> None:
        await self.execute(
            "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    async def kv_delete(self, key: str) -> None:
        await self.execute("DELETE FROM kv WHERE key=?", (key,))


class Tx:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self.conn = conn

    async def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        async with self.conn.execute(sql, tuple(params)) as cur:
            return cur.lastrowid or 0

    async def execute_rc(self, sql: str, params: Iterable[Any] = ()) -> int:
        async with self.conn.execute(sql, tuple(params)) as cur:
            return cur.rowcount

    async def fetchone(self, sql: str, params: Iterable[Any] = ()) -> aiosqlite.Row | None:
        async with self.conn.execute(sql, tuple(params)) as cur:
            return await cur.fetchone()

    async def fetchall(self, sql: str, params: Iterable[Any] = ()) -> list[aiosqlite.Row]:
        async with self.conn.execute(sql, tuple(params)) as cur:
            return list(await cur.fetchall())


def _split_sql(script: str) -> list[str]:
    return [s.strip() for s in script.split(";") if s.strip()]
