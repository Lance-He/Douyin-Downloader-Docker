"""任务队列与执行（RunWorker）。队列串行，同一时刻只执行一个任务。

1.1.0 新增：
- 多 Cookie：任务开始时按 ``cookie.pick_cookie`` 选一个；失效或被临时限制时切换（每个任务最多 2 次，
  用过的不再用，切换前等待 60 秒），因上一个 Cookie 失败的博主或作品用新 Cookie 重新处理，计数不重复；
- 原画：作品即将下载时探测，由 ``original.choose_source`` 决定，原画失败退回列表最高档；
- 下载完成后从本地文件读宽、高、编码，记录完成它的任务（works.run_id）。
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections import deque
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import settings_store
from .cookie import CookieRow, pick_cookie
from .engine import EmptyBody, EngineError, NotLoggedIn, RateLimited, RemoteFile, RemoteWork, WorkGone
from .errors import ApiError, not_found
from .fetcher import FetchError, atomic_write
from .mediainfo import probe_file
from .naming import ext_for, folder_name, work_file_name
from .original import ProbeFailed, VideoSpec, choose_source, probe_original
from .redact import redactor
from .repo import ACTIVE, add_run_log, prune_runs, sub_display_name, sub_log_name
from .timeutil import from_db, to_db

if TYPE_CHECKING:
    from .context import AppContext

log = logging.getLogger("app.worker")

TRIGGER_TEXT = {"schedule": "定时", "manual": "手动", "retry": "重试", "resume": "续跑"}
STATUS_TEXT = {"completed": "全部完成", "partial": "部分失败", "failed": "失败", "cancelled": "已取消",
               "interrupted": "已中断"}
NETWORK_STREAK = 5
COOKIE_STREAK = 2
CHECK_TIMEOUT = 85  # Cookie 检测上限（接口约定 90 秒内返回）
SPEED_WINDOW = 5.0
MAX_SWITCHES = 2
SWITCH_WAIT = 60
COOLDOWN = timedelta(minutes=60)
NETWORK_HINT = "可能是网络被抖音临时限制，稍后可重新检测"
EMPTY_LIMIT_MSG = "抖音连续返回空内容，可能被临时限制，已停止，稍后会按计划再试"
KEEP_ORIGINAL_MSG = "原画暂时获取不到，已保留现有的原画文件"


class AbortRun(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


@dataclass
class StreakEntry:
    item_id: int
    failed_incr: int = 0  # 因 Cookie 问题给 run_items.failed 加过的数，重做时要减回去
    empty: bool = False  # 这次是“200 空内容”（EmptyBody），不是明确的未登录


class CookieSwitched(Exception):
    """已换用新 Cookie，这些项要重新处理。"""

    def __init__(self, entries: list[StreakEntry]) -> None:
        super().__init__("cookie switched")
        self.entries = entries


@dataclass
class ActiveFile:
    work_id: int
    title: str
    file_index: int
    file_count: int
    downloaded: int = 0
    total: int | None = None
    attempt: int = 1


@dataclass
class RunProgress:
    run_id: int
    bytes: int = 0
    current_subscription: dict | None = None
    active: dict[tuple[int, int], ActiveFile] = field(default_factory=dict)
    samples: deque = field(default_factory=lambda: deque(maxlen=200))

    def sample(self, t: float) -> None:
        if not self.samples or t - self.samples[-1][0] >= 0.25:
            self.samples.append((t, self.bytes))

    def speed(self, now: float) -> int:
        while self.samples and now - self.samples[0][0] > SPEED_WINDOW:
            self.samples.popleft()
        if not self.samples:
            return 0
        t0, b0 = self.samples[0]
        dt = max(now - t0, 1.0)
        return int(max(self.bytes - b0, 0) / dt)


@dataclass
class RunState:
    run_id: int
    trigger: str
    scope: str
    concurrency: int
    min_free: int
    work_sem: asyncio.Semaphore
    original: bool = True
    units: int = 1  # 本次任务的博主数（重试任务为作品数），用于 Cookie 失效阈值
    cookie_id: int | None = None
    cookie: str = ""
    cookie_name: str = ""
    cookie_marked_valid: bool = False
    used_ids: list[int] = field(default_factory=list)
    switches: int = 0
    cookie_success: bool = False  # 当前 Cookie 在本任务中是否成功取到过作品（列表或详情）
    original_fallbacks: set[int] = field(default_factory=set)  # 原画不可用、用了列表档完成的作品
    any_success: bool = False  # 本任务中是否有 Cookie 成功取到过作品列表
    cookie_streak: int = 0
    streak: list[StreakEntry] = field(default_factory=list)
    finished_items: set[int] = field(default_factory=set)
    found: set[int] = field(default_factory=set)  # 已计入 works_found 的作品，重做时不重复累加
    conn_streak: list[tuple[int, int | None, bool]] = field(default_factory=list)


class RunWorker:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self.applied_cookie: str | None = None
        self.progress: RunProgress | None = None
        self.state: RunState | None = None
        self._current_run: int | None = None
        self._task: asyncio.Task | None = None
        self._run_task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._stopping = False
        self._finalizing = False
        self._check_lock = asyncio.Lock()

    # 状态 ----------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self._current_run is not None

    @property
    def current_run_id(self) -> int | None:
        return self._current_run

    def processing_subscription(self) -> int | None:
        p = self.progress
        return p.current_subscription["id"] if p and p.current_subscription else None

    def live(self, run_id: int) -> dict | None:
        p = self.progress
        if p and p.run_id == run_id:
            return {"bytes": p.bytes}
        return None

    # 生命周期 ------------------------------------------------------------
    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="run-worker")
        self.wake()

    def wake(self) -> None:
        self._wake.set()

    async def stop(self, timeout: float = 6.0) -> None:
        self._stopping = True
        if self._run_task and not self._run_task.done():
            self._run_task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(self._run_task), timeout)
            except (asyncio.CancelledError, TimeoutError, Exception):  # noqa: BLE001
                pass
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def _loop(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            while not self._stopping:
                row = await self.ctx.db.fetchone(
                    "SELECT id FROM runs WHERE status='queued' "
                    "ORDER BY CASE trigger WHEN 'resume' THEN 0 ELSE 1 END, id LIMIT 1")
                if not row:
                    break
                self._current_run = row["id"]
                self._run_task = asyncio.create_task(self._execute(row["id"]), name=f"run-{row['id']}")
                try:
                    await self._run_task
                except asyncio.CancelledError:
                    if self._stopping:
                        raise
                except Exception:  # noqa: BLE001
                    log.exception("任务执行异常")
                finally:
                    self._current_run = None
                    self._run_task = None

    # 创建任务 ------------------------------------------------------------
    async def _insert_run(self, trigger: str, scope: str, items: list[dict] | None = None,
                          subscriptions_total: int = 0, works_found: int = 0) -> int:
        now = to_db(self.ctx.clock.now())
        async with self.ctx.db.tx() as tx:
            run_id = await tx.execute(
                "INSERT INTO runs(trigger, status, scope, subscriptions_total, works_found, created_at) "
                "VALUES(?, 'queued', ?, ?, ?, ?)", (trigger, scope, subscriptions_total, works_found, now))
            for it in items or []:
                await tx.execute(
                    "INSERT INTO run_items(run_id, subscription_id, work_id, name) VALUES(?,?,?,?)",
                    (run_id, it.get("subscription_id"), it.get("work_id"), it.get("name", "")))
        await add_run_log(self.ctx.db, run_id, "info", f"任务已创建（{TRIGGER_TEXT.get(trigger, trigger)}）",
                          self.ctx.clock.now())
        self.wake()
        return run_id

    async def create_full_run(self, trigger: str) -> tuple[int, bool]:
        """全量任务。已有未结束的 schedule/manual 全量任务时返回它。"""
        row = await self.ctx.db.fetchone(
            "SELECT id FROM runs WHERE scope='all' AND trigger IN ('schedule','manual') "
            "AND status IN ('queued','running') ORDER BY id LIMIT 1")
        if row:
            return row["id"], False
        return await self._insert_run(trigger, "all"), True

    async def create_subs_run(self, sub_ids: list[int]) -> int:
        rows = await self.ctx.db.fetchall(
            f"SELECT * FROM subscriptions WHERE id IN ({','.join('?' * len(sub_ids))})", sub_ids)
        by_id = {r["id"]: r for r in rows}
        items = [{"subscription_id": i, "name": sub_display_name(by_id[i])} for i in sub_ids if i in by_id]
        return await self._insert_run("manual", "subs", items, subscriptions_total=len(items))

    async def create_retry_run(self, works: list[Any]) -> int:
        items = [{"work_id": w["id"], "name": w["title"] or w["aweme_id"]} for w in works]
        return await self._insert_run("retry", "works", items, works_found=len(items))

    # 启动恢复 ------------------------------------------------------------
    async def recover(self) -> None:
        db = self.ctx.db
        now = to_db(self.ctx.clock.now())
        await db.execute("UPDATE works SET status='pending' WHERE status='downloading'")
        running = await db.fetchall("SELECT id FROM runs WHERE status='running'")
        for r in running:
            await db.execute(
                "UPDATE runs SET status='interrupted', finished_at=?, needs_resume=1, "
                "message=COALESCE(message, '服务异常退出，任务中断') WHERE id=?", (now, r["id"]))
            await db.execute("UPDATE run_items SET status='skipped' WHERE run_id=? AND status IN ('queued','running')",
                             (r["id"],))
            await add_run_log(db, r["id"], "warning", "服务异常退出，任务中断", self.ctx.clock.now())
        for r in await db.fetchall("SELECT * FROM runs WHERE needs_resume=1 ORDER BY id"):
            items = await db.fetchall("SELECT * FROM run_items WHERE run_id=? AND status='skipped' ORDER BY id",
                                      (r["id"],))
            await db.execute("UPDATE runs SET needs_resume=0 WHERE id=?", (r["id"],))
            if not items:
                continue
            scope = "works" if r["scope"] == "works" else "subs"
            new_items = [{"subscription_id": i["subscription_id"], "work_id": i["work_id"], "name": i["name"]}
                         for i in items]
            new_id = await self._insert_run(
                "resume", scope, new_items,
                subscriptions_total=len(new_items) if scope == "subs" else 0,
                works_found=len(new_items) if scope == "works" else 0)
            await add_run_log(db, r["id"], "info", f"已创建续跑任务 #{new_id}", self.ctx.clock.now())

    # 取消 ----------------------------------------------------------------
    async def cancel(self, run_id: int) -> None:
        """幂等：重复或并发取消只生效一次；收尾阶段不会被打断。"""
        db = self.ctx.db
        row = await db.fetchone("SELECT * FROM runs WHERE id=?", (run_id,))
        if row is None:
            raise ApiError(404, "not_found", "任务不存在")
        if row["status"] not in ACTIVE:
            raise ApiError(409, "invalid_state", "任务已结束，无法取消")
        if row["status"] == "queued":
            now = to_db(self.ctx.clock.now())
            n = await db.execute_rc("UPDATE runs SET status='cancelled', cancel_requested=1, finished_at=?, "
                                    "message='任务已取消' WHERE id=? AND status='queued'", (now, run_id))
            if n:
                await db.execute("UPDATE run_items SET status='skipped' WHERE run_id=? AND status='queued'",
                                 (run_id,))
                await add_run_log(db, run_id, "info", "任务已取消", self.ctx.clock.now())
                return
            # 刚被 worker 取走开始运行，按运行中的任务处理
        n = await db.execute_rc(
            "UPDATE runs SET cancel_requested=1 WHERE id=? AND status='running' AND cancel_requested=0", (run_id,))
        if not n:
            return  # 已请求过取消，或任务刚刚结束
        if (self._current_run == run_id and self._run_task and not self._run_task.done()
                and not self._finalizing):
            self._run_task.cancel()

    # 执行 ----------------------------------------------------------------
    async def _log(self, run_id: int, level: str, message: str) -> None:
        await add_run_log(self.ctx.db, run_id, level, message, self.ctx.clock.now())

    async def _execute(self, run_id: int) -> None:
        db = self.ctx.db
        run = await db.fetchone("SELECT * FROM runs WHERE id=?", (run_id,))
        if run is None or run["status"] != "queued":
            return
        self.progress = RunProgress(run_id)
        self._finalizing = False
        status, reason, message = "completed", None, None
        log_level: str | None = None
        interrupted = False
        try:
            n = await db.execute_rc("UPDATE runs SET status='running', started_at=? WHERE id=? AND status='queued'",
                                    (to_db(self.ctx.clock.now()), run_id))
            if not n:  # 排队期间已被取消
                self.progress = None
                return
            settings = await settings_store.load(db)
            await self._log(run_id, "info", f"任务开始（{TRIGGER_TEXT.get(run['trigger'], run['trigger'])}）")
            if run["scope"] == "all":
                await self._create_all_items(run_id)
            rows = await self.ctx.cookies.rows()
            if not any(r.enabled for r in rows):
                raise AbortRun("cookie_missing", "没有已启用的抖音 Cookie，任务未执行")
            pick = pick_cookie(rows, self.ctx.clock.now(), allow_invalid=run["trigger"] != "schedule")
            if pick is None:
                raise AbortRun("cookie_invalid", "已启用的 Cookie 全部失效，定时任务未执行，请更新 Cookie 或重新检测")
            async with self.ctx.engine_lock:
                dl = settings["download"]
                state = RunState(
                    run_id=run_id, trigger=run["trigger"], scope=run["scope"],
                    concurrency=int(dl["concurrency"]),
                    min_free=int(dl["min_free_gb"]) * settings_store.GIB,
                    work_sem=asyncio.Semaphore(int(dl["concurrency"])),
                    original=bool(dl.get("original_quality", True)),
                    units=await db.scalar("SELECT COUNT(*) FROM run_items WHERE run_id=?", (run_id,)) or 1,
                )
                self.state = state
                await self._use_cookie(state, pick)
                if run["scope"] == "works":
                    await self._run_works(state)
                else:
                    await self._run_subs(state)
        except AbortRun as e:
            status, reason, message, log_level = "failed", e.reason, e.message, "error"
        except asyncio.CancelledError:
            if self._stopping:
                status, message, interrupted = "interrupted", "服务停止，任务中断，重启后自动续跑", True
                log_level = "warning"
            else:
                status, message, log_level = "cancelled", "任务已取消", "info"
        except Exception as e:  # noqa: BLE001
            log.exception("任务 #%s 内部错误", run_id)
            status, reason = "failed", "internal_error"
            message = redactor.redact(f"内部错误：{type(e).__name__}: {e}")[:500]
            log_level = "error"
        # 收尾不可被取消打断：之后的取消请求只记标记，不再 cancel 本任务；
        # 已经发出的取消（或进程停止时的取消）在等待收尾期间被吞掉，收尾在独立任务中写完数据库。
        self._finalizing = True
        task = asyncio.current_task()
        if task is not None:
            while task.uncancel():
                pass
        fin = asyncio.ensure_future(self._finish(run_id, status, reason, message, log_level, interrupted))
        while True:
            try:
                await asyncio.shield(fin)
                break
            except asyncio.CancelledError:
                if fin.done():
                    fin.result()
                    break
                if task is not None:
                    while task.uncancel():
                        pass

    async def _finish(self, run_id: int, status: str, reason: str | None, message: str | None,
                      log_level: str | None, interrupted: bool) -> None:
        try:
            if log_level and message:
                await self._log(run_id, log_level, message)
            await self._finalize(run_id, status, reason, message, interrupted)
        finally:
            self.progress = None
            self.state = None
            self._finalizing = False

    async def _finalize(self, run_id: int, status: str, reason: str | None, message: str | None,
                        interrupted: bool) -> None:
        db = self.ctx.db
        await db.execute("UPDATE works SET status='pending' WHERE status='downloading'")
        await db.execute("UPDATE run_items SET status='skipped' WHERE run_id=? AND status IN ('queued','running')",
                         (run_id,))
        row = await db.fetchone("SELECT * FROM runs WHERE id=?", (run_id,))
        if status == "completed":
            failed_items = await db.scalar(
                "SELECT COUNT(*) FROM run_items WHERE run_id=? AND status='failed'", (run_id,))
            if row["works_failed"] > 0 or failed_items:
                status = "partial"
        bytes_done = max(row["bytes_downloaded"], self.progress.bytes if self.progress else 0)
        st = self.state
        if st is not None and st.run_id == run_id and st.original_fallbacks:
            await self._log(run_id, "warning", f"{len(st.original_fallbacks)} 个作品未能获取原画，"
                                               "已下载清晰度列表最高档，可在作品页重新下载")
        await db.execute(
            "UPDATE runs SET status=?, reason=?, message=COALESCE(?, message), finished_at=?, "
            "bytes_downloaded=?, needs_resume=? WHERE id=?",
            (status, reason, message, to_db(self.ctx.clock.now()), bytes_done, 1 if interrupted else 0, run_id))
        await self._log(run_id, "info" if status in ("completed", "partial") else "warning",
                        f"任务结束：{STATUS_TEXT.get(status, status)}，完成 {row['works_completed']} 个，"
                        f"失败 {row['works_failed']} 个")
        await prune_runs(db)

    async def _create_all_items(self, run_id: int) -> None:
        subs = await self.ctx.db.fetchall("SELECT * FROM subscriptions WHERE enabled=1 ORDER BY id")
        async with self.ctx.db.tx() as tx:
            for s in subs:
                await tx.execute("INSERT INTO run_items(run_id, subscription_id, name) VALUES(?,?,?)",
                                 (run_id, s["id"], sub_display_name(s)))
            await tx.execute("UPDATE runs SET subscriptions_total=? WHERE id=?", (len(subs), run_id))

    async def _bump(self, run_id: int, **delta: int) -> None:
        sets = ", ".join(f"{k}={k}+?" for k in delta)
        await self.ctx.db.execute(f"UPDATE runs SET {sets} WHERE id=?", (*delta.values(), run_id))

    async def _count_found(self, state: RunState, wids: list[int]) -> None:
        new = [w for w in wids if w not in state.found]
        state.found.update(new)
        if new:
            await self._bump(state.run_id, works_found=len(new))

    async def _flush_bytes(self, run_id: int) -> None:
        if self.progress:
            await self.ctx.db.execute("UPDATE runs SET bytes_downloaded=MAX(bytes_downloaded, ?) WHERE id=?",
                                      (self.progress.bytes, run_id))

    # Cookie --------------------------------------------------------------
    async def _use_cookie(self, state: RunState, row: CookieRow) -> None:
        """调用方持有 engine_lock。"""
        if row.value != self.applied_cookie:
            await self.ctx.engine.set_cookie(row.value)
            self.applied_cookie = row.value
        state.cookie_id, state.cookie, state.cookie_name = row.id, row.value, row.name
        state.cookie_marked_valid = False
        state.cookie_success = False
        state.used_ids.append(row.id)
        state.cookie_streak = 0
        state.streak = []
        await self.ctx.cookies.mark_used(row.id, only_if_value=row.value)
        await self._log(state.run_id, "info", f"使用 Cookie「{row.name}」")

    async def _switch_cookie(self, state: RunState, why: str, *, require_uncooled: bool) -> bool:
        """换下一个 Cookie。只在没有进行中的下载时调用。成功返回 True。"""
        if state.switches >= MAX_SWITCHES:
            await self._log(state.run_id, "warning", f"{why}；本任务已切换 {MAX_SWITCHES} 次，不再切换")
            return False
        exclude = state.used_ids
        cand = pick_cookie(await self.ctx.cookies.rows(), self.ctx.clock.now(), exclude=exclude,
                           require_uncooled=require_uncooled)
        if cand is None:
            return False
        if self.progress and self.progress.active:  # 不应出现：切换点都在一批下载结束之后
            log.warning("切换 Cookie 时仍有进行中的下载")
        await self._log(state.run_id, "warning", f"{why}，{SWITCH_WAIT} 秒后切换到 Cookie「{cand.name}」")
        await self.ctx.clock.sleep(SWITCH_WAIT)
        # 等待期间可能被编辑、停用或删除，重新选
        cand = pick_cookie(await self.ctx.cookies.rows(), self.ctx.clock.now(), exclude=exclude,
                           require_uncooled=require_uncooled)
        if cand is None:
            await self._log(state.run_id, "warning", "等待期间可切换的 Cookie 已被停用或删除，不再切换")
            return False
        state.switches += 1
        await self._use_cookie(state, cand)
        await self._log(state.run_id, "info", f"已切换到 Cookie「{cand.name}」，重新处理受影响的项")
        return True

    async def _cookie_strike(self, state: RunState, why: str, item_id: int, *, explicit: bool = True,
                             failed_incr: int = 0, empty: bool = False) -> None:
        """explicit：接口明确返回未登录（NotLoggedIn）。此时阈值取 min(2, 本次任务的项数)，
        只有一个订阅时也能识别；“列表为空”属于推断，仍要求连续 2 个博主。

        达到阈值：当前 Cookie 标为失效，能换就换（抛 CookieSwitched，受影响的项重做），否则以 cookie_invalid 结束。"""
        state.cookie_streak += 1
        state.streak.append(StreakEntry(item_id, failed_incr, empty))
        await self._log(state.run_id, "warning", why)
        threshold = min(COOKIE_STREAK, max(state.units, 1)) if explicit else COOKIE_STREAK
        if state.cookie_streak < threshold:
            return
        assert state.cookie_id is not None
        entries = list(state.streak)  # _use_cookie 会清空 streak，先取出
        if state.cookie_success and all(en.empty for en in entries):
            # 这个 Cookie 本任务成功过，之后连续空内容：更像被临时限制。冷却，不标失效，定时不暂停
            until = self.ctx.clock.now() + COOLDOWN
            await self.ctx.cookies.set_cooldown(state.cookie_id, until, only_if_value=state.cookie)
            if await self._switch_cookie(
                    state, f"Cookie「{state.cookie_name}」连续返回空内容，可能被临时限制，"
                           f"冷却 {int(COOLDOWN.total_seconds() // 60)} 分钟", require_uncooled=True):
                raise CookieSwitched(entries)
            raise AbortRun("network_error", EMPTY_LIMIT_MSG)
        if threshold < COOKIE_STREAK:
            msg = "抖音拒绝了请求，Cookie 可能已失效，请更新 Cookie 后重试"
        else:
            msg = f"连续 {COOKIE_STREAK} 个博主未获取到作品，Cookie 可能已失效，请更新 Cookie 后重试"
        await self.ctx.cookies.set_status(state.cookie_id, "invalid", msg, only_if_value=state.cookie)
        self.ctx.scheduler.poke()
        if await self._switch_cookie(state, f"Cookie「{state.cookie_name}」可能已失效", require_uncooled=False):
            raise CookieSwitched(entries)
        if len(state.used_ids) > 1 and not state.any_success:
            msg = f"试过的 {len(state.used_ids)} 个 Cookie 都没有成功获取作品，{NETWORK_HINT}"
        raise AbortRun("cookie_invalid", msg)

    async def _rate_limited(self, state: RunState, e: RateLimited, item_id: int) -> None:
        """临时限制：冷却当前 Cookie（状态不变）；有未冷却的就切换并重做本博主。"""
        assert state.cookie_id is not None
        until = self.ctx.clock.now() + COOLDOWN
        await self.ctx.cookies.set_cooldown(state.cookie_id, until, only_if_value=state.cookie)
        if await self._switch_cookie(state, f"Cookie「{state.cookie_name}」被临时限制（{e.message}），"
                                            f"冷却 {int(COOLDOWN.total_seconds() // 60)} 分钟",
                                     require_uncooled=True):
            raise CookieSwitched([StreakEntry(item_id)])

    async def _cookie_ok(self, state: RunState) -> None:
        """取到一页作品或一个作品详情。不清零连续失败计数（第 2 页才被拒绝也要能识别）；
        有尚未清零的拒绝时也不写回 valid，避免同一任务内 valid / invalid 来回跳。"""
        state.cookie_success = True
        state.any_success = True
        if state.streak:
            return
        await self._mark_valid(state)

    async def _cookie_settled(self, state: RunState) -> None:
        """一个博主完整处理成功（重试任务：一个作品取到详情）：清零连续失败计数。"""
        state.cookie_streak = 0
        state.streak = []
        if state.cookie_success:
            await self._mark_valid(state)

    async def _mark_valid(self, state: RunState) -> None:
        if state.cookie_marked_valid or state.cookie_id is None:
            return
        state.cookie_marked_valid = True
        row = await self.ctx.cookies.get(state.cookie_id)
        if row is not None and row.status != "valid":
            if await self.ctx.cookies.set_status(state.cookie_id, "valid", "任务中成功获取作品列表",
                                                 only_if_value=state.cookie):
                self.ctx.scheduler.poke()

    async def _prepare_redo(self, state: RunState, entries: list[StreakEntry], current: int) -> list[Any]:
        """把要重做的项改回 queued，撤销它们已经计入的数，返回按原顺序的项。"""
        incr: dict[int, int] = {}
        for en in entries:
            incr[en.item_id] = incr.get(en.item_id, 0) + en.failed_incr
        incr.setdefault(current, 0)
        db = self.ctx.db
        for item_id, n in incr.items():
            if item_id in state.finished_items:
                state.finished_items.discard(item_id)
                if state.scope != "works":
                    await self._bump(state.run_id, subscriptions_done=-1)
            await db.execute("UPDATE run_items SET status='queued', error=NULL, failed=MAX(failed-?, 0) WHERE id=?",
                             (n, item_id))
        ids = list(incr)
        rows = await db.fetchall(f"SELECT * FROM run_items WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id",
                                 ids)
        return rows

    # 博主 ----------------------------------------------------------------
    async def _run_subs(self, state: RunState) -> None:
        db = self.ctx.db
        queue = deque(await db.fetchall("SELECT * FROM run_items WHERE run_id=? AND status='queued' ORDER BY id",
                                        (state.run_id,)))
        while queue:
            item = queue.popleft()
            sub = await db.fetchone("SELECT * FROM subscriptions WHERE id=?", (item["subscription_id"],))
            if sub is None:
                await db.execute("UPDATE run_items SET status='skipped', error='订阅已删除' WHERE id=?", (item["id"],))
                await self._bump(state.run_id, subscriptions_done=1)
                state.finished_items.add(item["id"])
                continue
            await db.execute("UPDATE run_items SET status='running' WHERE id=?", (item["id"],))
            assert self.progress
            self.progress.current_subscription = {"id": sub["id"], "name": sub_display_name(sub)}
            try:
                error = await self._process_subscription(state, sub, item["id"])
            except CookieSwitched as e:
                redo = await self._prepare_redo(state, e.entries, item["id"])
                queue.extendleft(reversed(redo))
                self.progress.current_subscription = None
                continue
            await db.execute("UPDATE run_items SET status=?, error=? WHERE id=?",
                             ("failed" if error else "completed", error, item["id"]))
            await self._bump(state.run_id, subscriptions_done=1)
            state.finished_items.add(item["id"])
            self.progress.current_subscription = None
            if error is None:
                await self._cookie_settled(state)

    async def _sub_failed(self, sub: Any, message: str) -> None:
        await self.ctx.db.execute("UPDATE subscriptions SET last_error=?, last_checked_at=? WHERE id=?",
                                  (message, to_db(self.ctx.clock.now()), sub["id"]))

    async def _process_subscription(self, state: RunState, sub: Any, item_id: int) -> str | None:
        db, engine = self.ctx.db, self.ctx.engine
        now = lambda: to_db(self.ctx.clock.now())  # noqa: E731
        try:
            profile = await engine.get_profile(sub["sec_user_id"])
        except EngineError as e:
            name = sub_log_name(sub)
            await self._log(state.run_id, "info", f"开始处理博主：{name}")
            await self._sub_failed(sub, e.message)
            await self._log(state.run_id, "warning", f"{name}：获取主页信息失败：{e.message}")
            if isinstance(e, NotLoggedIn):
                await self._cookie_strike(state, f"{name}：{e.message}", item_id, empty=isinstance(e, EmptyBody))
            return e.message
        folder = sub["folder"] or folder_name(profile.nickname, profile.uid or None, sub["sec_user_id"][-12:])
        remote_count = profile.aweme_count
        await db.execute(
            "UPDATE subscriptions SET nickname=?, uid=?, avatar_url=?, remote_count=COALESCE(?, remote_count), "
            "folder=? WHERE id=?",
            (profile.nickname or sub["nickname"], profile.uid or sub["uid"], profile.avatar_url,
             remote_count, folder, sub["id"]))
        sub = await db.fetchone("SELECT * FROM subscriptions WHERE id=?", (sub["id"],))
        name = sub_display_name(sub)
        await self._log(state.run_id, "info", f"开始处理博主：{sub_log_name(sub)}")
        await db.execute("UPDATE run_items SET name=? WHERE id=?", (name, item_id))
        if self.progress:
            self.progress.current_subscription = {"id": sub["id"], "name": name}
        await self._cache_avatar(sub)

        pending = {r["aweme_id"]: r["id"] for r in await db.fetchall(
            "SELECT id, aweme_id FROM works WHERE subscription_id=? AND status='pending'", (sub["id"],))}
        backfill = bool(sub["backfill_done"])
        synced_until = from_db(sub["synced_until"])
        newest: datetime | None = None  # 本次扫描见到的非置顶作品的最新发布时间
        seen = 0
        got_items = False
        scan_error: str | None = None
        finished = False
        try:
            async with aclosing(engine.iter_pages(sub["sec_user_id"], remote_count)) as pages:
                async for page in pages:
                    got_items = True
                    seen += len(page)
                    await self._cookie_ok(state)
                    entries: list[tuple[int, RemoteWork]] = []
                    all_known = True
                    oldest: datetime | None = None  # 本页非置顶作品的最早发布时间
                    for rw in page:
                        wid, download = await self._upsert_work(sub, rw)
                        if not rw.is_top:
                            if download is None:
                                all_known = False
                            oldest = rw.published_at if oldest is None else min(oldest, rw.published_at)
                            newest = rw.published_at if newest is None else max(newest, rw.published_at)
                        if download is None:  # 新作品
                            entries.append((wid, rw))
                        elif download:
                            pending.pop(rw.aweme_id, None)
                            entries.append((wid, rw))
                    if entries:
                        await self._count_found(state, [wid for wid, _ in entries])
                        await self._download_batch(state, entries, item_id)
                    # 01 §5.2 第 4 步：本页至少一个非置顶作品、非置顶的都已在库中、且最早的不晚于 synced_until
                    if (backfill and all_known and oldest is not None and synced_until is not None
                            and oldest <= synced_until):
                        break
                else:
                    finished = True
        except NotLoggedIn as e:
            scan_error = e.message
            await self._sub_failed(sub, scan_error)
            await self._cookie_strike(state, f"{name}：{e.message}", item_id, empty=isinstance(e, EmptyBody))
        except RateLimited as e:
            await self._rate_limited(state, e, item_id)  # 能切换时抛 CookieSwitched
            scan_error = e.message
            await self._log(state.run_id, "warning", f"{name}：获取作品列表失败：{e.message}")
        except EngineError as e:
            scan_error = e.message
            await self._log(state.run_id, "warning", f"{name}：获取作品列表失败：{e.message}")

        if scan_error is None and not got_items and remote_count and remote_count > 0:
            scan_error = f"作品列表为空，但主页显示有 {remote_count} 个作品"
            await self._sub_failed(sub, scan_error)
            await self._cookie_strike(state, f"{name}：{scan_error}", item_id, explicit=False)

        if finished and not backfill and scan_error is None:
            await db.execute("UPDATE subscriptions SET backfill_done=1 WHERE id=?", (sub["id"],))
            if remote_count and seen < remote_count * 0.9 and remote_count - seen > 2:
                await self._log(state.run_id, "warning",
                                f"{name}：历史作品已翻完，但只看到 {seen} 个，主页显示 {remote_count} 个"
                                "（可能有私密、已删除或仅粉丝可见的作品）")

        if scan_error is None and newest is not None:
            # 扫描正常结束（翻完或满足停止条件）才更新；出错、取消、中断时不会执行到这里
            await db.execute("UPDATE subscriptions SET synced_until=? WHERE id=?", (to_db(newest), sub["id"]))

        if scan_error is None and pending:
            await self._log(state.run_id, "info", f"{name}：{len(pending)} 个遗留作品未出现在列表中，逐个获取地址")
            await self._count_found(state, list(pending.values()))
            for aweme_id, wid in pending.items():
                await self._download_by_detail(state, wid, aweme_id, item_id)

        await db.execute("UPDATE subscriptions SET last_checked_at=?, last_error=? WHERE id=?",
                         (now(), scan_error, sub["id"]))
        await self._log(state.run_id, "info", f"博主处理完成：{name}")
        return scan_error

    async def _upsert_work(self, sub: Any, rw: RemoteWork) -> tuple[int, bool | None]:
        """返回 (work_id, 是否需要下载)；新作品返回 None 作为第二项。"""
        db = self.ctx.db
        row = await db.fetchone("SELECT id, status, subscription_id FROM works WHERE aweme_id=?", (rw.aweme_id,))
        if row is None:
            wid = await db.execute(
                "INSERT INTO works(aweme_id, subscription_id, author_sec_user_id, author_name, title, type, "
                "published_at, duration, share_url, status, folder, file_count, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,'pending',?,?,?)",
                (rw.aweme_id, sub["id"], rw.author_sec_user_id or sub["sec_user_id"],
                 rw.author_name or sub["nickname"] or "", rw.title, rw.type, to_db(rw.published_at),
                 rw.duration, rw.share_url, sub["folder"], len(rw.files), to_db(self.ctx.clock.now())))
            return wid, None
        if row["subscription_id"] is None:
            await db.execute("UPDATE works SET subscription_id=? WHERE id=?", (sub["id"], row["id"]))
        return row["id"], row["status"] == "pending"

    async def _cache_avatar(self, sub: Any) -> None:
        url = sub["avatar_url"]
        path = self.ctx.config.avatars_dir / str(sub["id"])
        if not url or (sub["has_avatar"] and path.exists()):
            return
        got = await self.ctx.fetcher.fetch_small(url, self.ctx.engine.download_headers())
        if got:
            await asyncio.to_thread(atomic_write, path, got[0])
            await self.ctx.db.execute("UPDATE subscriptions SET has_avatar=1 WHERE id=?", (sub["id"],))

    # 作品重试 ------------------------------------------------------------
    async def _run_works(self, state: RunState) -> None:
        db = self.ctx.db
        queue = deque(await db.fetchall("SELECT * FROM run_items WHERE run_id=? AND status='queued' ORDER BY id",
                                        (state.run_id,)))
        while queue:
            item = queue.popleft()
            work = await db.fetchone("SELECT * FROM works WHERE id=?", (item["work_id"],))
            if work is None or work["status"] != "pending":
                st = "completed" if work is not None and work["status"] == "completed" else "skipped"
                await db.execute("UPDATE run_items SET status=? WHERE id=?", (st, item["id"]))
                state.finished_items.add(item["id"])
                continue
            await db.execute("UPDATE run_items SET status='running' WHERE id=?", (item["id"],))
            try:
                await self._download_by_detail(state, work["id"], work["aweme_id"], item["id"])
            except CookieSwitched as e:
                redo = await self._prepare_redo(state, e.entries, item["id"])
                queue.extendleft(reversed(redo))
                continue
            work = await db.fetchone("SELECT status, error, redownload FROM works WHERE id=?", (work["id"],))
            ok = work is not None and work["status"] == "completed" and not work["error"]
            await db.execute("UPDATE run_items SET status=?, error=? WHERE id=?",
                             ("completed" if ok else "failed", None if ok else (work["error"] if work else None),
                              item["id"]))
            state.finished_items.add(item["id"])

    async def _download_by_detail(self, state: RunState, wid: int, aweme_id: str, item_id: int) -> None:
        try:
            rw = await self.ctx.engine.get_work(aweme_id)
        except WorkGone as e:
            await self._mark_failed_without_download(state, wid, item_id, e.message, connection=False)
            return
        except NotLoggedIn as e:
            await self._log(state.run_id, "warning", f"作品 {aweme_id}：{e.message}")
            await db_item_fail(self.ctx, item_id)
            await self._cookie_strike(state, f"作品 {aweme_id}：{e.message}", item_id, failed_incr=1,
                                      empty=isinstance(e, EmptyBody))
            return
        except EngineError as e:
            await self._mark_failed_without_download(state, wid, item_id, e.message, connection=True)
            return
        await self._cookie_ok(state)
        if state.scope == "works":  # 重试任务：一个作品取到详情就清零
            await self._cookie_settled(state)
        await self._download_batch(state, [(wid, rw)], item_id)

    async def _mark_failed_without_download(self, state: RunState, wid: int, item_id: int, message: str,
                                            connection: bool) -> None:
        db = self.ctx.db
        work = await db.fetchone("SELECT * FROM works WHERE id=?", (wid,))
        if work is None or work["status"] != "pending":
            return
        if work["redownload"]:
            n = await db.execute_rc("UPDATE works SET status='completed', redownload=0, error=? "
                                    "WHERE id=? AND status='pending'", (f"重新下载失败：{message}", wid))
        else:
            n = await db.execute_rc("UPDATE works SET status='failed', error=? WHERE id=? AND status='pending'",
                                    (message, wid))
        if not n:  # 期间被删除
            return
        await self._log(state.run_id, "warning", f"作品 {work['aweme_id']} 失败：{message}")
        await self._work_failed(state, wid, item_id, bool(work["redownload"]), connection)

    # 下载 ----------------------------------------------------------------
    async def _download_batch(self, state: RunState, entries: list[tuple[int, RemoteWork]], item_id: int) -> None:
        try:
            async with asyncio.TaskGroup() as tg:
                for wid, rw in entries:
                    tg.create_task(self._download_work(state, wid, rw, item_id))
        except* AbortRun as eg:
            raise eg.exceptions[0] from None
        except* FetchError as eg:  # 不应出现，保险起见
            raise eg.exceptions[0] from None

    def _check_disk(self, state: RunState) -> None:
        free = self.ctx.disk_usage(self.ctx.config.download_dir).free
        if free < state.min_free:
            gb = state.min_free // settings_store.GIB
            raise AbortRun("disk_low", f"下载目录剩余空间不足 {gb} GB，任务已停止")

    async def _download_work(self, state: RunState, wid: int, rw: RemoteWork, item_id: int) -> None:
        async with state.work_sem:
            await self._download_work_inner(state, wid, rw, item_id)

    async def _plan_sources(self, state: RunState, rw: RemoteWork, idx: int, rf: RemoteFile,
                            keep_original: bool = False
                            ) -> tuple[list[tuple[str, str, str | None, dict[str, str], Any]], bool]:
        """返回 (依次尝试的 (url, key, source, headers, refresh), 原画是否不可用)。原画在前时，失败后退回列表。

        keep_original：重新下载、现有文件是原画且仍在磁盘上。此时原画不可用就返回空计划（保留现有文件，
        不白下列表档），选了原画也不退回列表；只有 choose_source 判断列表更好时才用列表替换。"""
        engine = self.ctx.engine
        source = "list" if rf.kind == "video" else None
        plan = [(rf.url, rf.key, source, engine.download_headers(), self._refresher(rw.aweme_id, idx))]
        if not (state.original and rw.type == "video" and rf.kind == "video"):
            return plan, False
        url = engine.original_url(rf.uri) if rf.uri else ""
        if not url:
            return ([] if keep_original else plan), keep_original
        headers = engine.original_headers()
        lst = VideoSpec(rf.width, rf.height, rf.size, rf.codec)
        try:
            orig = await probe_original(self.ctx.fetcher, self.ctx.clock, url, headers)
        except ProbeFailed as e:
            if keep_original:
                await self._log(state.run_id, "info", f"作品 {rw.aweme_id}：原画查询失败（{e.message}），"
                                                      "保留现有的原画文件，不用清晰度列表替换")
                return [], True
            await self._log(state.run_id, "info", f"作品 {rw.aweme_id}：原画查询失败，使用清晰度列表（{e.message}）")
            return plan, True
        choice = choose_source(lst, orig)
        await self._log(state.run_id, "info",
                        f"作品 {rw.aweme_id}：{'使用原画' if choice == 'original' else '使用清晰度列表'}"
                        f"（原画 {_spec_text(orig)}；列表 {_spec_text(lst)}）")
        if choice != "original":
            return plan, False
        orig_step = (url, f"original:{rf.uri}", "original", headers, self._original_refresher(rw.aweme_id, idx))
        return ([orig_step] if keep_original else [orig_step, *plan]), False

    async def _download_work_inner(self, state: RunState, wid: int, rw: RemoteWork, item_id: int) -> None:
        db, cfg = self.ctx.db, self.ctx.config
        work = await db.fetchone("SELECT * FROM works WHERE id=?", (wid,))
        if work is None or work["status"] != "pending":
            return
        # 带状态条件抢占：读到 pending 之后作品可能刚被删除
        claimed = await db.execute_rc(
            "UPDATE works SET status='downloading', title=?, type=?, duration=?, share_url=?, file_count=?, "
            "published_at=? WHERE id=? AND status='pending'",
            (rw.title, rw.type, rw.duration, rw.share_url or work["share_url"], len(rw.files),
             to_db(rw.published_at), wid))
        if not claimed:
            return
        work = await db.fetchone("SELECT * FROM works WHERE id=?", (wid,))
        redownload = bool(work["redownload"])
        folder = work["folder"]
        date = rw.published_at.astimezone(cfg.tz).strftime("%Y-%m-%d")
        existing = {r["idx"]: r for r in await db.fetchall("SELECT * FROM work_files WHERE work_id=?", (wid,))}
        failures: list[FetchError] = []
        # 重新下载：idx -> (tmp, rel, mime, size, source)
        new_files: dict[int, tuple[Path, str, str, int, str | None]] = {}
        title = rw.title or rw.aweme_id
        assert self.progress
        progress = self.progress
        kept_original = False  # 只拿到列表档、保留了现有原画文件
        fell_back = False  # 原画不可用，用了列表档
        for idx, rf in enumerate(rw.files):
            if not redownload and idx in existing:
                ex = existing[idx]
                p = cfg.download_dir / ex["rel_path"]
                if p.is_file() and p.stat().st_size == ex["size_bytes"]:
                    continue
            self._check_disk(state)
            ex = existing.get(idx)
            keep_original = bool(
                redownload and state.original and ex is not None and ex["source"] == "original"
                and (cfg.download_dir / ex["rel_path"]).is_file())
            plan, unavailable = await self._plan_sources(state, rw, idx, rf, keep_original)
            if not plan:
                kept_original = True
                failures.append(FetchError("keep", KEEP_ORIGINAL_MSG))
                await self._log(state.run_id, "warning", f"作品 {rw.aweme_id}：{KEEP_ORIGINAL_MSG}")
                continue
            fell_back = fell_back or unavailable
            af = ActiveFile(work_id=wid, title=title, file_index=idx, file_count=len(rw.files))
            progress.active[(wid, idx)] = af

            def on_progress(done: int, total: int | None, af: ActiveFile = af) -> None:
                delta = done - af.downloaded
                if delta > 0:
                    progress.bytes += delta
                af.downloaded, af.total = done, total
                progress.sample(self.ctx.clock.monotonic())

            def on_attempt(n: int, af: ActiveFile = af) -> None:
                af.attempt = n

            def on_start(offset: int, total: int | None, af: ActiveFile = af) -> None:
                # 续传时 downloaded 从已有的 offset 起算，offset 部分不计入本次任务的字节数和速度
                af.downloaded, af.total = offset, total

            res = None
            source: str | None = None
            error: FetchError | None = None
            try:
                for step, (url, key, src, headers, refresh) in enumerate(plan):
                    try:
                        res = await self.ctx.fetcher.download(
                            url=url, key=key, name=f"{rw.aweme_id}_{idx}", headers=headers, refresh=refresh,
                            on_attempt=on_attempt, on_progress=on_progress, on_start=on_start,
                            isolated=src == "original")
                        source = src
                        error = None
                        break
                    except FetchError as e:
                        error = e
                        if src == "original" and e.kind != "gone" and step + 1 < len(plan):
                            await self._log(state.run_id, "info",
                                            f"作品 {rw.aweme_id}：原画下载失败（{e.message}），改用清晰度列表重新下载")
                            fell_back = True
                            continue
                        break
            finally:
                progress.active.pop((wid, idx), None)
            if res is None:
                assert error is not None
                if keep_original and error.kind != "gone":
                    kept_original = True
                    error = FetchError("keep", f"{KEEP_ORIGINAL_MSG}（{error.message}）")
                failures.append(error)
                await self._log(state.run_id, "warning",
                                f"作品 {rw.aweme_id} 第 {idx + 1}/{len(rw.files)} 个文件下载失败：{error.message}")
                if error.kind == "gone":
                    break
                continue
            ext = ext_for(res.mime, rf.kind)
            fname = work_file_name(date, rw.title, rw.aweme_id,
                                   None if rw.type == "video" else idx, ext)
            rel = f"{folder}/{fname}"
            if redownload:
                new_files[idx] = (res.path, rel, res.mime, res.size, source)
                continue
            final = cfg.download_dir / rel
            await asyncio.to_thread(_place, res.path, final)
            self.ctx.fetcher.discard(f"{rw.aweme_id}_{idx}")
            old = existing.get(idx)
            if old is not None and old["rel_path"] != rel:
                _unlink(cfg.download_dir / old["rel_path"])
            info = await asyncio.to_thread(probe_file, final, res.mime)
            await db.execute(
                "INSERT INTO work_files(work_id, idx, rel_path, mime, size_bytes, width, height, codec, source, "
                "probed) VALUES(?,?,?,?,?,?,?,?,?,1) "
                "ON CONFLICT(work_id, idx) DO UPDATE SET rel_path=excluded.rel_path, mime=excluded.mime, "
                "size_bytes=excluded.size_bytes, width=excluded.width, height=excluded.height, "
                "codec=excluded.codec, source=excluded.source, probed=1",
                (wid, idx, rel, res.mime, res.size, *_info_cols(info), source))
        await self._flush_bytes(state.run_id)

        if not failures:
            if redownload:
                await self._commit_redownload(wid, rw, new_files, existing)
            has_cover = await self._save_cover(work, rw, force=redownload)
            size = await db.scalar("SELECT COALESCE(SUM(size_bytes),0) FROM work_files WHERE work_id=?", (wid,))
            await db.execute(
                "UPDATE works SET status='completed', redownload=0, error=NULL, size_bytes=?, downloaded_at=?, "
                "has_cover=?, run_id=? WHERE id=?",
                (size, to_db(self.ctx.clock.now()), 1 if has_cover else 0, state.run_id, wid))
            await self._bump(state.run_id, works_completed=1)
            await db.execute("UPDATE run_items SET completed=completed+1 WHERE id=?", (item_id,))
            await self._log(state.run_id, "info", f"下载完成：{title}" + (f"（{len(rw.files)} 个文件）"
                                                                    if len(rw.files) > 1 else ""))
            state.conn_streak.clear()
            if fell_back:
                state.original_fallbacks.add(wid)
            return

        n = len(rw.files)
        msg = f"{len(failures)}/{n} 个文件下载失败：{failures[0].message}"
        if any(e.kind == "gone" for e in failures):
            msg = "作品已不存在"
        if redownload:
            for tmp, *_ in new_files.values():
                _unlink(tmp)
            for idx in new_files:
                self.ctx.fetcher.discard(f"{rw.aweme_id}_{idx}")
            error = KEEP_ORIGINAL_MSG if kept_original else f"重新下载失败，已保留原文件：{msg}"
            await db.execute("UPDATE works SET status='completed', redownload=0, error=? WHERE id=?",
                             (error, wid))
        else:
            has_cover = await self._save_cover(work, rw, force=False)
            size = await db.scalar("SELECT COALESCE(SUM(size_bytes),0) FROM work_files WHERE work_id=?", (wid,))
            await db.execute("UPDATE works SET status='failed', error=?, size_bytes=?, has_cover=? WHERE id=?",
                             (msg, size, 1 if has_cover else 0, wid))
        await self._log(state.run_id, "warning", f"作品 {rw.aweme_id} 失败：{msg}")
        connection = all(e.kind == "connection" for e in failures)
        await self._work_failed(state, wid, item_id, redownload, connection)

    async def _work_failed(self, state: RunState, wid: int, item_id: int | None, redownload: bool,
                           connection: bool) -> None:
        db = self.ctx.db
        await self._bump(state.run_id, works_failed=1)
        if item_id is not None:
            await db.execute("UPDATE run_items SET failed=failed+1 WHERE id=?", (item_id,))
        if not connection:
            state.conn_streak.clear()
            return
        state.conn_streak.append((wid, item_id, redownload))
        if len(state.conn_streak) >= NETWORK_STREAK:
            streak, state.conn_streak = state.conn_streak, []
            for w, it, redl in streak:
                await db.execute("UPDATE works SET status='pending', error=NULL, redownload=? WHERE id=?",
                                 (1 if redl else 0, w))
                if it is not None:
                    await db.execute("UPDATE run_items SET failed=MAX(failed-1,0) WHERE id=?", (it,))
            await self._bump(state.run_id, works_failed=-len(streak))
            raise AbortRun("network_error", f"连续 {NETWORK_STREAK} 个作品因网络连接错误失败，任务已停止，"
                                            "这些作品保持待下载")

    def _refresher(self, aweme_id: str, idx: int):  # noqa: ANN202
        async def refresh() -> tuple[str, str]:
            try:
                new = await self.ctx.engine.get_work(aweme_id)
            except WorkGone as e:
                raise FetchError("gone", e.message) from e
            if idx >= len(new.files):
                raise FetchError("gone", "作品文件已不存在")
            f = new.files[idx]
            return f.url, f.key
        return refresh

    def _original_refresher(self, aweme_id: str, idx: int):  # noqa: ANN202
        """原画地址每次请求都会重新跳转，不会过期；只在作品已不存在时停止。"""
        async def refresh() -> tuple[str, str]:
            try:
                new = await self.ctx.engine.get_work(aweme_id)
            except WorkGone as e:
                raise FetchError("gone", e.message) from e
            if idx >= len(new.files) or not new.files[idx].uri:
                raise FetchError("content", "原画地址已不可用")
            uri = new.files[idx].uri
            return self.ctx.engine.original_url(uri), f"original:{uri}"
        return refresh

    async def _commit_redownload(self, wid: int, rw: RemoteWork,
                                 new_files: dict[int, tuple[Path, str, str, int, str | None]],
                                 existing: dict[int, Any]) -> None:
        cfg = self.ctx.config
        new_rel = {v[1] for v in new_files.values()}
        infos = {}
        for idx, (tmp, rel, mime, _size, _src) in new_files.items():
            await asyncio.to_thread(_place, tmp, cfg.download_dir / rel)
            self.ctx.fetcher.discard(f"{rw.aweme_id}_{idx}")
            infos[idx] = await asyncio.to_thread(probe_file, cfg.download_dir / rel, mime)
        for ex in existing.values():
            if ex["rel_path"] not in new_rel:
                _unlink(cfg.download_dir / ex["rel_path"])
        async with self.ctx.db.tx() as tx:
            await tx.execute("DELETE FROM work_files WHERE work_id=?", (wid,))
            for idx, (_tmp, rel, mime, size, src) in sorted(new_files.items()):
                await tx.execute(
                    "INSERT INTO work_files(work_id, idx, rel_path, mime, size_bytes, width, height, codec, source, "
                    "probed) VALUES(?,?,?,?,?,?,?,?,?,1)",
                    (wid, idx, rel, mime, size, *_info_cols(infos.get(idx)), src))

    async def _save_cover(self, work: Any, rw: RemoteWork, force: bool) -> bool:
        path = self.ctx.config.covers_dir / rw.aweme_id
        if work["has_cover"] and path.exists() and not force:
            return True
        url = rw.cover_url or next((f.url for f in rw.files if f.kind == "image"), None)
        if url:
            got = await self.ctx.fetcher.fetch_small(url, self.ctx.engine.download_headers())
            if got:
                await asyncio.to_thread(atomic_write, path, got[0])
                return True
        return path.exists()

    # Cookie 检测 ---------------------------------------------------------
    async def check_cookie(self, cookie_id: int) -> None:
        ctx = self.ctx
        row = await ctx.cookies.get(cookie_id)
        if row is None:
            raise not_found("Cookie 不存在")
        if self._check_lock.locked():
            raise ApiError(409, "busy", "另一个 Cookie 正在检测，请稍后再试")
        async with self._check_lock:
            queued = await ctx.db.scalar("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')")
            if self.busy or queued:
                raise ApiError(409, "busy", "有任务正在运行或排队，请稍后再检测")
            await self._check(row)

    async def _check(self, row: CookieRow) -> None:
        ctx = self.ctx
        cid, cookie = row.id, row.value

        async def keep(msg: str) -> None:
            cur = await ctx.cookies.get(cid)
            await ctx.cookies.set_status(cid, cur.status if cur else "unverified", msg, only_if_value=cookie)

        sub = await ctx.db.fetchone("SELECT * FROM subscriptions ORDER BY id LIMIT 1")
        if sub is None:
            await ctx.cookies.set_status(cid, "unverified", "还没有订阅，无法检测。添加订阅后再检测",
                                         only_if_value=cookie)
            return
        async with ctx.engine_lock:
            if cookie != self.applied_cookie:
                await ctx.engine.set_cookie(cookie)
                self.applied_cookie = cookie
            try:
                async with asyncio.timeout(CHECK_TIMEOUT):
                    profile = await ctx.engine.get_profile(sub["sec_user_id"])
                    got: list | None = None
                    gen = ctx.engine.iter_pages(sub["sec_user_id"], profile.aweme_count)
                    try:
                        async for page in gen:
                            got = page
                            break
                    finally:
                        await gen.aclose()
            except TimeoutError:
                await keep("检测超时，请确认 NAS 能访问抖音后再试")
                return
            except NotLoggedIn as e:
                await ctx.cookies.set_status(cid, "invalid", f"检测未通过：{e.message}", only_if_value=cookie)
                return
            except EngineError as e:
                await keep(f"检测失败：{e.message}")
                return
        if got:
            if await ctx.cookies.set_status(cid, "valid", "检测通过：成功获取作品列表", only_if_value=cookie):
                await ctx.cookies.set_cooldown(cid, None, only_if_value=cookie)
            ctx.scheduler.poke()
        elif profile.aweme_count:
            await ctx.cookies.set_status(
                cid, "invalid", f"检测未通过：作品列表为空，但主页显示有 {profile.aweme_count} 个作品",
                only_if_value=cookie)
        else:
            await ctx.cookies.set_status(cid, "unverified", "第一个订阅的博主没有可见作品，无法判断 Cookie 是否有效",
                                         only_if_value=cookie)


def _spec_text(s: VideoSpec) -> str:
    dims = f"{s.width}×{s.height}" if s.width and s.height else "宽高未知"
    size = f"{s.size / 1024 / 1024:.1f} MB" if s.size else "大小未知"
    return f"{dims}，{s.codec or '编码未知'}，{size}"


def _info_cols(info: Any) -> tuple[int | None, int | None, str | None]:
    if info is None:
        return None, None, None
    return info.width, info.height, info.codec


async def db_item_fail(ctx: "AppContext", item_id: int) -> None:
    await ctx.db.execute("UPDATE run_items SET failed=failed+1 WHERE id=?", (item_id,))


def _place(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


def _unlink(p: Path) -> None:
    try:
        p.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        log.warning("删除文件失败 %s: %s", p, e)
