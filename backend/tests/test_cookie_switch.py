"""F3–F5、F7：多 Cookie 的失效切换、临时限制冷却、切换上限、等待与取消、定时暂停与恢复、脱敏。"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.engine import RequestFailed
from app.redact import RedactingFormatter
from tests.conftest import blob, sec
from tests.fake_clock import FakeClock
from tests.fake_engine import video

API = "/api/v1"
A = "sessionid_ss=cookieAAAAsecret1; ttwid=ttwidAAAAsecret"
B = "sessionid_ss=cookieBBBBsecret2; ttwid=ttwidBBBBsecret"
C = "sessionid_ss=cookieCCCCsecret3"
D = "sessionid_ss=cookieDDDDsecret4"


def aid(n: int) -> str:
    return f"72{n:017d}"


async def _cookies(env, *pairs: tuple[str, str]) -> list[int]:
    ids = []
    for name, value in pairs:
        r = await env.client.post(f"{API}/cookies", json={"name": name, "cookie": value})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


async def _status(env) -> dict[str, dict]:
    return {c["name"]: c for c in (await env.client.get(f"{API}/cookies")).json()["items"]}


async def _logs(env, run_id: int) -> list[str]:
    return [r["message"] for r in await env.db.fetchall("SELECT message FROM run_logs WHERE run_id=? ORDER BY id",
                                                        (run_id,))]


def _users(env, files, n: int, per_user: int = 1, page_size: int | None = None) -> list[str]:
    files.add("v.mp4", blob(3000, 7))
    secs = []
    for i in range(1, n + 1):
        works = [video(aid(i * 100 + j), files.url("v.mp4"), days_ago=j) for j in range(per_user)]
        env.engine.add_user(sec(i), f"博主{i}", str(i), works)
        secs.append(sec(i))
    if page_size:
        env.engine.page_size = page_size
    return secs


async def test_invalid_switch_redo_counts(make_env, files):
    """F3：第一个失效后换第二个，受影响的博主用新 Cookie 重新处理并成功，任务完成，计数不重复。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    env.engine.invalid_cookies = {"cookieAAAA"}
    secs = _users(env, files, 3)
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "completed", run
    assert (run["subscriptions_total"], run["subscriptions_done"], run["works_found"], run["works_completed"],
            run["works_failed"]) == (3, 3, 3, 3, 0)
    assert [(i["status"], i["completed"], i["failed"], i["error"]) for i in run["items"]] == \
        [("completed", 1, 0, None)] * 3
    st = await _status(env)
    assert st["甲"]["status"] == "invalid" and st["乙"]["status"] == "valid" and st["乙"]["active"]
    assert st["甲"]["last_used_at"] and st["乙"]["last_used_at"]
    assert env.clock.sleeps.count(60) == 1
    # 两个受影响的博主用新 Cookie 重新请求
    prof = [(s, c) for k, s, c in env.engine.calls if k == "profile"]
    assert prof == [(secs[0], A), (secs[1], A), (secs[0], B), (secs[1], B), (secs[2], B)]
    logs = await _logs(env, run["id"])
    assert any("Cookie「甲」可能已失效" in m and "切换到 Cookie「乙」" in m for m in logs)
    assert any("已切换到 Cookie「乙」" in m for m in logs)
    assert all("secret" not in m for m in logs)
    subs = (await env.client.get(f"{API}/subscriptions")).json()["items"]
    assert all(s["last_error"] is None for s in subs)
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["cookie"]["status"] == "valid" and d["cookie"]["invalid"] == 1 and d["cookie"]["active"]["name"] == "乙"
    assert d["schedule"]["paused_reason"] is None


async def test_invalid_midway_after_downloads(make_env, files):
    """失效发生在列表第 2 页（第 1 页已下载）：重做时已完成的作品不重复下载、不重复计数。
    只有一个博主时接口明确拒绝的阈值为 1（沿用 1.0.0）；多个博主的情况见 test_review_r1.py。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    env.engine.invalid_cookies = {"cookieAAAA"}
    env.engine.invalid_from_page = 1
    secs = _users(env, files, 1, per_user=4, page_size=2)
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "completed", run
    assert (run["subscriptions_done"], run["works_found"], run["works_completed"], run["works_failed"]) == \
        (1, 4, 4, 0)
    assert files.specs["v.mp4"].hits == 4
    assert [(i["status"], i["completed"], i["failed"]) for i in run["items"]] == [("completed", 4, 0)]
    assert (await _status(env))["甲"]["status"] == "invalid"
    assert await env.db.scalar("SELECT COUNT(*) FROM works WHERE status='completed' AND run_id=?", (run["id"],)) == 4
    assert [c for k, _s, c in env.engine.calls if k == "pages"] == [A, B]


async def test_retry_run_switch(make_env, files):
    """重试任务：详情接口对第一个 Cookie 返回未登录，切换后重做，run_items 的 failed 不残留。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    secs = _users(env, files, 1, per_user=2)
    await env.add_subs(*secs)
    files.specs["v.mp4"].fail_always = 503
    run = await env.run_and_wait()
    assert run["works_failed"] == 2
    files.specs["v.mp4"].fail_always = None
    env.engine.invalid_cookies = {"cookieAAAA"}
    env.engine.calls.clear()
    ids = [w["id"] for w in await env.db.fetchall("SELECT id FROM works ORDER BY id")]
    r = await env.client.post(f"{API}/works/retry", json={"ids": ids})
    run = await env.wait_run(r.json()["run"]["id"])
    assert run["status"] == "completed", run
    assert (run["works_found"], run["works_completed"], run["works_failed"]) == (2, 2, 0)
    assert [(i["status"], i["completed"], i["failed"]) for i in run["items"]] == [("completed", 1, 0)] * 2
    assert [c for k, _s, c in env.engine.calls if k == "detail"] == [A, A, B, B]


async def test_rate_limited_cooldown_and_switch(make_env, files):
    """F4：中途空内容 → 当前 Cookie 冷却 60 分钟（状态不变），切换到未冷却的，重做该博主。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    env.engine.limited_cookies = {"cookieAAAA"}
    secs = _users(env, files, 2, per_user=4, page_size=2)
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "completed", run
    assert (run["subscriptions_done"], run["works_found"], run["works_completed"], run["works_failed"]) == \
        (2, 8, 8, 0)
    st = await _status(env)
    assert st["甲"]["status"] == "valid"  # 前面的页成功过；冷却不改状态
    until = datetime.fromisoformat(st["甲"]["cooldown_until"])
    assert until.astimezone(UTC) > env.clock.now() + timedelta(minutes=58)
    assert st["乙"]["active"] is True and st["甲"]["active"] is False  # 冷却期间排在后面
    logs = await _logs(env, run["id"])
    assert any("Cookie「甲」被临时限制" in m and "冷却 60 分钟" in m and "切换到 Cookie「乙」" in m for m in logs)
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] is None and d["cookie"]["status"] == "valid"
    # 冷却结束后甲重新排在前面
    env.clock.advance(3601)
    st = await _status(env)
    assert st["甲"]["active"] is True and st["甲"]["cooldown_until"] is None


async def test_rate_limited_single_cookie_like_1_0_0(make_env, files):
    """F4：只有一个 Cookie 时：冷却，但不切换；记该博主失败，继续下一个；不标失效，定时不暂停。"""
    env = await make_env()
    env.engine.limited_cookies = {"abcd1234secretvalue"}
    files.add("v.mp4", blob(3000, 7))
    env.engine.add_user(sec(1), "多页", "1", [video(aid(i), files.url("v.mp4"), days_ago=i) for i in range(4)])
    env.engine.add_user(sec(2), "单页", "2", [video(aid(9), files.url("v.mp4"))])
    env.engine.page_size = 2
    await env.add_subs(sec(1), sec(2))
    run = await env.run_and_wait()
    assert run["status"] == "partial" and run["reason"] is None
    assert [(i["status"], i["completed"]) for i in run["items"]] == [("failed", 2), ("completed", 1)]
    assert "临时限制" in run["items"][0]["error"]
    assert run["works_completed"] == 3 and run["subscriptions_done"] == 2
    st = (await env.client.get(f"{API}/cookies")).json()["items"][0]
    assert st["status"] == "valid" and st["cooldown_until"] is not None and st["active"] is True
    assert env.clock.sleeps.count(60) == 0
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] is None
    sub = await env.db.fetchone("SELECT backfill_done, last_error FROM subscriptions WHERE sec_user_id=?", (sec(1),))
    assert sub["backfill_done"] == 0 and "临时限制" in sub["last_error"]


async def test_rate_limited_all_cooling_no_switch(make_env, files):
    """另一个 Cookie 也在冷却：不切换，沿用 1.0.0 行为。"""
    env = await make_env(cookie=None)
    ids = await _cookies(env, ("甲", A), ("乙", B))
    await env.db.execute("UPDATE cookies SET cooldown_until=? WHERE id=?",
                         ((env.clock.now() + timedelta(minutes=30)).isoformat(), ids[1]))
    env.engine.limited_cookies = {"cookieAAAA"}
    secs = _users(env, files, 1, per_user=4, page_size=2)
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "partial" and [i["status"] for i in run["items"]] == ["failed"]
    assert {c for _k, _s, c in env.engine.calls} == {A}


async def test_switch_limit_and_all_failed_hint(make_env, files):
    """F5：每个任务最多切换 2 次；全部试过的都没成功过时提示可能是网络被临时限制。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B), ("丙", C), ("丁", D))
    env.engine.invalid_cookies = {"cookieAAAA", "cookieBBBB", "cookieCCCC"}
    secs = _users(env, files, 2)
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert "试过的 3 个 Cookie 都没有成功获取作品" in run["message"] and "网络被抖音临时限制" in run["message"]
    assert env.clock.sleeps.count(60) == 2
    used = [c for _k, _s, c in env.engine.calls]
    assert D not in used and used.count(A) == 2 and used.count(B) == 2 and used.count(C) == 2
    st = await _status(env)
    assert [st[n]["status"] for n in ("甲", "乙", "丙", "丁")] == ["invalid", "invalid", "invalid", "unverified"]
    logs = await _logs(env, run["id"])
    assert any("不再切换" in m for m in logs)
    # 最后一个 Cookie（丙）处理完博主 1（失败）后在博主 2 达到阈值，不再切换；博主 1 只计一次
    assert run["subscriptions_done"] == 1 and run["works_found"] == 0
    assert [i["status"] for i in run["items"]] == ["failed", "skipped"]


async def test_used_cookie_not_reused(make_env, files):
    """F5：同一任务内用过的不再用：甲被限制后换乙，乙失效时不会回到甲（即使甲未失效）。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    env.engine.limited_cookies = {"cookieAAAA"}
    env.engine.invalid_cookies = {"cookieBBBB"}
    secs = _users(env, files, 1, per_user=4, page_size=2)
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert "网络被抖音临时限制" not in run["message"]  # 甲成功过
    seq = [c for k, _s, c in env.engine.calls if k == "profile"]
    assert seq == [A, B]
    assert run["works_completed"] == 2 and run["works_found"] == 2


class GateClock(FakeClock):
    """60 秒的切换等待会真的挂起，直到 gate 被设置。"""

    def __init__(self) -> None:
        super().__init__()
        self.gate = asyncio.Event()
        self.waiting = asyncio.Event()

    async def sleep(self, seconds: float) -> None:
        if seconds == 60:
            self.waiting.set()
            await self.gate.wait()
        await super().sleep(seconds)


async def test_switch_wait_cancellable(make_env, files):
    """F5：切换前等待 60 秒，等待期间可以取消；作品保持 pending。"""
    clock = GateClock()
    env = await make_env(cookie=None, clock=clock)
    await _cookies(env, ("甲", A), ("乙", B))
    env.engine.invalid_cookies = {"cookieAAAA"}
    secs = _users(env, files, 2)
    await env.add_subs(*secs)
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await asyncio.wait_for(clock.waiting.wait(), 10)
    assert (await env.client.post(f"{API}/runs/{run_id}/cancel")).status_code == 202
    run = await env.wait_run(run_id, timeout=10)
    assert run["status"] == "cancelled"
    assert B not in [c for _k, _s, c in env.engine.calls]
    assert (await _status(env))["甲"]["status"] == "invalid"


async def test_switch_wait_then_candidate_removed(make_env, files):
    """等待期间备用 Cookie 被停用：不再切换，任务以 cookie_invalid 结束。"""
    clock = GateClock()
    env = await make_env(cookie=None, clock=clock)
    ids = await _cookies(env, ("甲", A), ("乙", B))
    env.engine.invalid_cookies = {"cookieAAAA"}
    secs = _users(env, files, 2)
    await env.add_subs(*secs)
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await asyncio.wait_for(clock.waiting.wait(), 10)
    await env.client.patch(f"{API}/cookies/{ids[1]}", json={"enabled": False})
    clock.gate.set()
    run = await env.wait_run(run_id)
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert B not in [c for _k, _s, c in env.engine.calls]


async def test_schedule_pause_and_resume(make_env, files):
    """F5：已启用的全部失效时定时暂停；检测通过后恢复。冷却不让定时暂停。"""
    from tests.test_scheduler import _enable, t  # noqa: PLC0415

    clock = FakeClock(t(2026, 12, 28, 2, 0))
    env = await make_env(cookie=None, clock=clock, start_worker=False)
    ids = await _cookies(env, ("甲", A), ("乙", B))
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), "http://127.0.0.1:1/x")])
    await env.add_subs(sec(1))
    await env.db.execute("UPDATE cookies SET status='invalid'")
    await _enable(env, "01:00", "06:00")
    assert await env.ctx.scheduler.tick() is None
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] == "cookie_invalid" and d["cookie"]["status"] == "invalid"
    # 手动任务仍可创建，用排在最前的
    r = await env.client.post(f"{API}/runs")
    assert r.status_code == 201
    await env.client.post(f"{API}/runs/{r.json()['id']}/cancel")
    # 冷却中的也算可用
    await env.db.execute("UPDATE cookies SET status='valid', cooldown_until=? WHERE id=?",
                         ((clock.now() + timedelta(hours=1)).isoformat(), ids[1]))
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] is None and d["cookie"]["active"]["name"] == "乙"
    assert d["cookie"]["invalid"] == 1
    assert await env.ctx.scheduler.tick() is not None


async def test_schedule_resume_after_check(make_env, files):
    from tests.test_scheduler import _enable, t  # noqa: PLC0415

    clock = FakeClock(t(2026, 12, 28, 2, 0))
    env = await make_env(cookie=None, clock=clock)
    ids = await _cookies(env, ("甲", A), ("乙", B))
    env.engine.add_user(sec(1), "博主", "1", [])
    await env.add_subs(sec(1))
    await env.db.execute("UPDATE cookies SET status='invalid'")
    await _enable(env, "01:00", "06:00")
    assert await env.ctx.scheduler.tick() is None
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), "http://127.0.0.1:1/x")])
    r = await env.client.post(f"{API}/cookies/{ids[1]}/check")
    assert r.json()["status"] == "valid"
    assert (await env.client.get(f"{API}/dashboard")).json()["schedule"]["paused_reason"] is None
    assert await env.ctx.scheduler.tick() is not None


async def test_no_cookie_content_anywhere(make_env, files, caplog):
    """F7：接口响应、任务日志、服务日志、数据目录里除数据库当前内容和备份以外，都没有任何 Cookie 的内容；
    删除、替换的旧值在数据库文件里也不残留。"""
    env = await make_env(cookie=None)
    ids = await _cookies(env, ("甲", A), ("乙", B), ("丙", C))
    env.engine.invalid_cookies = {"cookieAAAA"}
    files.add("v.mp4", blob(3000, 7))
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    env.engine.add_user(sec(2), "博主2", "2", [video(aid(2), files.url("v.mp4"))])
    env.engine.add_user(sec(3), "博主3", "3", [])
    env.engine.profile_errors[sec(3)] = RequestFailed(f"请求失败 Cookie: {C} 以及 {A}")
    await env.add_subs(sec(1), sec(2), sec(3))
    formatter = RedactingFormatter("%(name)s %(message)s")
    with caplog.at_level(logging.DEBUG):
        run = await env.run_and_wait()
        await env.client.post(f"{API}/cookies/{ids[1]}/check")
        # 替换乙、删除丙
        await env.client.patch(f"{API}/cookies/{ids[1]}", json={"cookie": D})
        await env.client.delete(f"{API}/cookies/{ids[2]}")
        run2 = await env.run_and_wait()
    secrets = ["cookieAAAAsecret1", "ttwidAAAAsecret", "cookieBBBBsecret2", "ttwidBBBBsecret",
               "cookieCCCCsecret3", "cookieDDDDsecret4"]
    bodies = []
    for path in ("/dashboard", "/cookies", "/subscriptions", f"/runs/{run['id']}", f"/runs/{run['id']}/logs",
                 f"/runs/{run2['id']}/logs", "/runs", "/works", "/settings"):
        r = await env.client.get(API + path)
        assert r.status_code == 200, path
        bodies.append(r.text)
    for t_ in bodies:
        assert all(s not in t_ for s in secrets), t_[:300]
    rows = await env.db.fetchall("SELECT message FROM run_logs")
    assert any("请求失败" in r["message"] for r in rows)
    assert all(s not in r["message"] for r in rows for s in secrets)
    logs = "\n".join(formatter.format(r) for r in caplog.records)
    assert all(s not in logs for s in secrets)
    # 数据目录：数据库文件里只有当前两个 Cookie（甲、丁）；被替换的乙、被删除的丙不残留；其他文件里一个都没有
    await env.db.checkpoint()
    data_dir = env.ctx.config.data_dir
    current = {"cookieAAAAsecret1", "ttwidAAAAsecret", "cookieDDDDsecret4"}
    for p in data_dir.rglob("*"):
        if not p.is_file() or "backup" in p.parts:
            continue
        raw = p.read_bytes()
        allowed = current if p.name.startswith("app.db") else set()
        for s in secrets:
            if s not in allowed:
                assert s.encode() not in raw, (p, s)
    for p in env.ctx.config.download_dir.rglob("*"):
        if p.is_file():
            assert all(s.encode() not in p.read_bytes() for s in secrets), p


async def test_pick_cookie_pure():
    from app.cookie import CookieRow, pick_cookie

    now = datetime(2026, 12, 30, tzinfo=UTC)

    def row(i, pos, status="valid", enabled=True, cool=None):  # noqa: ANN001, ANN202
        return CookieRow(i, f"c{i}", f"v{i}", enabled, pos, status, None,
                         now + timedelta(minutes=cool) if cool is not None else None, "", None, None)

    rows = [row(1, 2), row(2, 1, cool=10), row(3, 3, status="invalid"), row(4, 0, enabled=False)]
    assert pick_cookie(rows, now).id == 1  # 未冷却的优先
    assert pick_cookie(rows, now, exclude=[1]).id == 2  # 只剩冷却的
    assert pick_cookie(rows, now, exclude=[1], require_uncooled=True) is None
    rows2 = [row(1, 1, cool=30), row(2, 2, cool=5)]
    assert pick_cookie(rows2, now).id == 2  # 都在冷却：最早结束的
    rows3 = [row(1, 2, status="invalid"), row(2, 1, status="invalid"), row(3, 0, enabled=False)]
    assert pick_cookie(rows3, now) is None
    assert pick_cookie(rows3, now, allow_invalid=True).id == 2  # 手动任务：排在最前的已启用
    assert pick_cookie([row(1, 1, cool=-5)], now, require_uncooled=True).id == 1  # 冷却已过

