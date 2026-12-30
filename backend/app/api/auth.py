"""系统、登录与概览接口。"""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from .. import VERSION, settings_store
from ..context import AppContext
from ..errors import ApiError, validation
from ..repo import run_to_api, work_to_api
from ..security import SESSION_DAYS, hash_password, new_token, token_hash, verify_password
from ..timeutil import out, to_db
from .deps import PASSWORD_KEY, SESSION_COOKIE, get_ctx, is_initialized, require_auth, session_expiry, session_valid

router = APIRouter()

DISCLAIMER = (
    "免责声明\n"
    "1. 本工具（源码：https://github.com/Lance-He/Douyin-Downloader-Docker，GPL-3.0）基于开源项目 DouK-Downloader（https://github.com/JoeanAmier/TikTokDownloader）二次开发，"
    "仅供个人学习与研究，用于在局域网内保存你有权访问的抖音公开作品。\n"
    "2. 请遵守所在地法律法规及抖音平台的用户协议，尊重作者的著作权与隐私，"
    "不得将下载内容用于商业用途或二次传播，由此产生的一切后果由使用者自行承担。\n"
    "3. 本工具需要你提供自己的抖音 Cookie，Cookie 以明文保存在本机数据库中，请妥善保管设备与备份。\n"
    "4. 抖音接口随时可能变化，本工具不保证可用性，也不对因使用本工具造成的任何损失负责。\n"
    "继续使用即表示你已阅读并同意以上条款。"
)


class SetupBody(BaseModel):
    password: str
    accept_disclaimer: bool


class LoginBody(BaseModel):
    password: str


class PasswordBody(BaseModel):
    old_password: str
    new_password: str


def _check_password(value: str, field: str) -> None:
    if not 8 <= len(value) <= 128:
        raise validation("密码长度应为 8–128 位", {field: "密码长度应为 8–128 位"})


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _new_session(ctx: AppContext, response: Response) -> None:
    token = new_token()
    now = ctx.clock.now()
    await ctx.db.execute("DELETE FROM sessions WHERE expires_at <= ?", (to_db(now),))
    await ctx.db.execute("INSERT INTO sessions(token_hash, created_at, expires_at) VALUES(?,?,?)",
                         (token_hash(token), to_db(now), session_expiry(ctx)))
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="strict", path="/", secure=False)


@router.get("/health")
async def health(ctx: AppContext = Depends(get_ctx)) -> dict:
    return {"status": "ok", "version": VERSION, "timezone": ctx.config.tz_name}


@router.get("/auth/state")
async def auth_state(request: Request, ctx: AppContext = Depends(get_ctx)) -> dict:
    initialized = await is_initialized(ctx)
    authenticated = initialized and await session_valid(ctx, request.cookies.get(SESSION_COOKIE))
    return {"initialized": initialized, "authenticated": authenticated, "disclaimer": DISCLAIMER}


@router.post("/auth/setup", status_code=204)
async def setup(body: SetupBody, ctx: AppContext = Depends(get_ctx)) -> Response:
    if await is_initialized(ctx):
        raise ApiError(409, "already_initialized", "已经完成首次设置，请直接登录")
    _check_password(body.password, "password")
    if body.accept_disclaimer is not True:
        raise validation("需要同意免责声明", {"accept_disclaimer": "需要同意免责声明"})
    hashed = await asyncio.to_thread(hash_password, body.password)
    if await is_initialized(ctx):  # 并发设置
        raise ApiError(409, "already_initialized", "已经完成首次设置，请直接登录")
    await ctx.db.kv_set(PASSWORD_KEY, hashed)
    await ctx.db.kv_set("disclaimer_accepted_at", to_db(ctx.clock.now()))
    response = Response(status_code=204)
    await _new_session(ctx, response)
    return response


@router.post("/auth/login", status_code=204)
async def login(body: LoginBody, request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    if not await is_initialized(ctx):
        raise ApiError(401, "not_initialized", "尚未完成首次设置")
    ip = _client_ip(request)
    now = ctx.clock.monotonic()
    if (left := ctx.limiter.locked(ip, now)) > 0:
        raise ApiError(429, "too_many_attempts", f"登录失败次数过多，请 {int(left // 60) + 1} 分钟后再试")
    stored = await ctx.db.kv_get(PASSWORD_KEY)
    ok = await asyncio.to_thread(verify_password, body.password, stored)
    if not ok:
        ctx.limiter.fail(ip, now)
        raise ApiError(401, "bad_password", "密码错误")
    ctx.limiter.success(ip)
    response = Response(status_code=204)
    await _new_session(ctx, response)
    return response


@router.post("/auth/logout", status_code=204, dependencies=[Depends(require_auth)])
async def logout(request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await ctx.db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict")
    return response


@router.post("/auth/password", status_code=204, dependencies=[Depends(require_auth)])
async def change_password(body: PasswordBody, ctx: AppContext = Depends(get_ctx)) -> Response:
    stored = await ctx.db.kv_get(PASSWORD_KEY)
    if not await asyncio.to_thread(verify_password, body.old_password, stored):
        raise ApiError(401, "bad_password", "原密码错误")
    _check_password(body.new_password, "new_password")
    hashed = await asyncio.to_thread(hash_password, body.new_password)
    await ctx.db.kv_set(PASSWORD_KEY, hashed)
    await ctx.db.execute("DELETE FROM sessions")
    response = Response(status_code=204)
    await _new_session(ctx, response)
    return response


@router.get("/dashboard", dependencies=[Depends(require_auth)])
async def dashboard(ctx: AppContext = Depends(get_ctx)) -> dict:
    db, tz = ctx.db, ctx.config.tz
    current = await db.fetchone(
        "SELECT * FROM runs WHERE status IN ('running','queued') "
        "ORDER BY CASE status WHEN 'running' THEN 0 ELSE 1 END, id LIMIT 1")
    last = await db.fetchone(
        "SELECT * FROM runs WHERE status NOT IN ('running','queued') ORDER BY finished_at DESC, id DESC LIMIT 1")
    settings = await settings_store.load(db)
    min_free = int(settings["download"]["min_free_gb"]) * settings_store.GIB
    try:
        usage = ctx.disk_usage(ctx.config.download_dir)
        disk = {"total": int(usage.total), "free": int(usage.free), "min_free": min_free,
                "low": int(usage.free) < min_free}
    except OSError:
        disk = {"total": 0, "free": 0, "min_free": min_free, "low": True}
    counts_row = await db.fetchone(
        "SELECT SUM(status='completed') AS c, SUM(status IN ('pending','downloading')) AS p, "
        "SUM(status='failed') AS f, SUM(CASE WHEN status!='deleted' THEN size_bytes ELSE 0 END) AS s FROM works")
    recent = await db.fetchall(
        "SELECT * FROM works WHERE status='completed' ORDER BY downloaded_at DESC, id DESC LIMIT 12")
    today = ctx.clock.now().astimezone(tz).date()
    day_start = datetime.combine(today, time.min, tzinfo=tz)
    today_row = await db.fetchone(
        "SELECT COUNT(*) AS w, COUNT(DISTINCT COALESCE('s' || subscription_id, 'a' || author_sec_user_id)) AS s "
        "FROM works WHERE status='completed' AND downloaded_at >= ? AND downloaded_at < ?",
        (to_db(day_start), to_db(datetime.combine(today + timedelta(days=1), time.min, tzinfo=tz))))
    next_at = await ctx.scheduler.next_run_at()
    return {
        "cookie": await ctx.cookies.summary(),
        "schedule": {
            "enabled": bool(settings["schedule"]["enabled"]),
            "next_run_at": out(next_at, tz) if next_at else None,
            "paused_reason": await ctx.scheduler.paused_reason(),
        },
        "current_run": run_to_api(current, tz, ctx.worker.live(current["id"])) if current else None,
        "last_run": run_to_api(last, tz) if last else None,
        "disk": disk,
        "counts": {
            "subscriptions": await db.scalar("SELECT COUNT(*) FROM subscriptions") or 0,
            "works_completed": counts_row["c"] or 0,
            "works_pending": counts_row["p"] or 0,
            "works_failed": counts_row["f"] or 0,
            "size_bytes": counts_row["s"] or 0,
        },
        "today": {"works": today_row["w"] or 0, "subscriptions": today_row["s"] or 0},
        "recent_works": [work_to_api(r, tz) for r in recent],
    }
