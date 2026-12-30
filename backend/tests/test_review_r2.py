"""联调问题：切换 Cookie 前等待的 60 秒里，正在用的 Cookie 已标 invalid，但还有别的可用 Cookie。
此时 CookieSummary.status 不能是 invalid（02：invalid 只在已启用的全部失效时出现），定时也不能判为暂停。"""

from __future__ import annotations

import asyncio

from tests.conftest import blob, sec
from tests.fake_engine import video
from tests.test_cookie_switch import A, B, GateClock, _cookies

API = "/api/v1"


async def test_summary_during_switch_wait(make_env, files):
    clock = GateClock()
    env = await make_env(cookie=None, clock=clock)
    ids = await _cookies(env, ("甲", A), ("乙", B))
    await env.db.execute("UPDATE cookies SET status='valid', message='乙检测通过' WHERE id=?", (ids[1],))
    env.engine.invalid_cookies = {"cookieAAAA"}
    files.add("v.mp4", blob(3000, 7))
    for i in (1, 2):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(f"76{i:017d}", files.url("v.mp4"))])
    await env.add_subs(sec(1), sec(2))
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await asyncio.wait_for(clock.waiting.wait(), 10)

    # 等待中：甲已标 invalid，仍是正在使用的那个
    assert (await env.db.fetchone("SELECT status FROM cookies WHERE id=?", (ids[0],)))["status"] == "invalid"
    s = await env.ctx.cookies.summary()
    assert s["status"] == "valid" and s["message"] == "乙检测通过", s
    assert s["active"] == {"id": ids[0], "name": "甲"}  # active 仍返回正在使用的那个
    assert (s["enabled"], s["invalid"]) == (2, 1)
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["cookie"] == s
    assert d["schedule"]["paused_reason"] is None
    assert await env.ctx.scheduler.paused_reason() is None
    lst = (await env.client.get(f"{API}/cookies")).json()
    assert [(x["name"], x["status"], x["active"]) for x in lst["items"]] == [("甲", "invalid", True),
                                                                             ("乙", "valid", False)]

    clock.gate.set()
    run = await env.wait_run(run_id)
    assert run["status"] == "completed"
    s = await env.ctx.cookies.summary()
    assert s["status"] == "valid" and s["active"]["name"] == "乙"


async def test_summary_next_one_unverified(make_env, files):
    """接下来会用的那个还没检测过：status 为 unverified（不是 invalid）。"""
    clock = GateClock()
    env = await make_env(cookie=None, clock=clock)
    ids = await _cookies(env, ("甲", A), ("乙", B))
    env.engine.invalid_cookies = {"cookieAAAA"}
    files.add("v.mp4", blob(3000, 7))
    for i in (1, 2):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(f"76{i:017d}", files.url("v.mp4"))])
    await env.add_subs(sec(1), sec(2))
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await asyncio.wait_for(clock.waiting.wait(), 10)
    s = await env.ctx.cookies.summary()
    assert s["status"] == "unverified" and s["message"] is None and s["active"]["id"] == ids[0]
    assert await env.ctx.scheduler.paused_reason() is None
    clock.gate.set()
    await env.wait_run(run_id)


async def test_summary_all_invalid_still_invalid(make_env, files):
    """已启用的全部失效时仍为 invalid，定时暂停（对照）。"""
    env = await make_env(cookie=None, start_worker=False)
    await _cookies(env, ("甲", A), ("乙", B))
    await env.db.execute("UPDATE cookies SET status='invalid', message='失效'")
    s = await env.ctx.cookies.summary()
    assert s["status"] == "invalid" and s["active"]["name"] == "甲" and s["message"] == "失效"
    assert await env.ctx.scheduler.paused_reason() == "cookie_invalid"
