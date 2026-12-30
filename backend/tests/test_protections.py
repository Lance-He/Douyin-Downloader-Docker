"""A13：四种保护（cookie_missing、cookie_invalid、disk_low、network_error），未处理作品仍为 pending。"""

from __future__ import annotations

from app.engine import NotLoggedIn
from tests.conftest import GIB, blob, sec
from tests.fake_engine import video

API = "/api/v1"


def aid(n: int) -> str:
    return f"7{n:018d}"


async def test_cookie_missing(make_env, files):
    env = await make_env(cookie=None, start_worker=False)
    s = sec(1)
    env.engine.add_user(s, "博主", "1", [])
    await env.add_subs(s)
    r = await env.client.post(f"{API}/runs")
    assert r.status_code == 409 and r.json()["error"]["code"] == "cookie_missing"
    r = await env.client.post(f"{API}/works/retry", json={"ids": [1]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "cookie_missing"
    # 定时：没有 Cookie 时暂停，不创建任务
    st = (await env.client.get(f"{API}/settings")).json()
    st["schedule"].update(enabled=True, window_start="00:00", window_end="23:59")
    await env.client.put(f"{API}/settings", json=st)
    assert await env.ctx.scheduler.tick() is None
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] == "cookie_missing"
    assert await env.db.scalar("SELECT COUNT(*) FROM runs") == 0

    # 排队期间 Cookie 被删除
    r = await env.client.post(f"{API}/cookies", json={"cookie": "sessionid_ss=abcdef123"})
    cid = r.json()["id"]
    st["schedule"]["enabled"] = False
    await env.client.put(f"{API}/settings", json=st)
    r = await env.client.post(f"{API}/runs")
    assert r.status_code == 201 and r.json()["status"] == "queued"
    await env.client.delete(f"{API}/cookies/{cid}")
    env.ctx.worker.start()
    run = await env.wait_run(r.json()["id"])
    assert run["status"] == "failed" and run["reason"] == "cookie_missing"
    assert [i["status"] for i in run["items"]] == ["skipped"]


async def test_cookie_invalid_not_logged_in(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    for i in range(1, 4):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(aid(i), files.url("v.mp4"))])
    await env.add_subs(sec(1), sec(2), sec(3))
    env.engine.not_logged_in = True
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert [i["status"] for i in run["items"]] == ["failed", "skipped", "skipped"]
    cookie = (await env.client.get(f"{API}/dashboard")).json()["cookie"]
    assert cookie["status"] == "invalid"
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] == "cookie_invalid"
    st = (await env.client.get(f"{API}/settings")).json()
    st["schedule"].update(enabled=True, window_start="00:00", window_end="23:59")
    await env.client.put(f"{API}/settings", json=st)
    assert await env.ctx.scheduler.tick() is None  # 定时暂停

    # 仍允许手动任务；正常取到作品后恢复为 valid
    env.engine.not_logged_in = False
    st["schedule"]["enabled"] = False
    await env.client.put(f"{API}/settings", json=st)
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    assert (await env.client.get(f"{API}/dashboard")).json()["cookie"]["status"] == "valid"


async def test_cookie_invalid_empty_lists(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    for i in range(1, 4):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(aid(i), files.url("v.mp4"))], empty_list=True,
                            aweme_count=10)
    await env.add_subs(sec(1), sec(2), sec(3))
    run = await env.run_and_wait()
    assert run["reason"] == "cookie_invalid"
    assert await env.db.scalar("SELECT COUNT(*) FROM works") == 0


async def test_empty_list_with_unknown_count_not_counted(make_env, files):
    env = await make_env()
    for i in range(1, 4):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [], aweme_count=None, empty_list=True)
    await env.add_subs(sec(1), sec(2), sec(3))
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["reason"] is None


async def test_disk_low_keeps_pending(make_env, files):
    env = await make_env(free=5 * GIB)
    s = sec(1)
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(s, "博主", "1", [video(aid(i), files.url("v.mp4")) for i in range(1, 4)])
    await env.add_subs(s)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "disk_low" and "10 GB" in run["message"]
    rows = await env.db.fetchall("SELECT status FROM works")
    assert [r["status"] for r in rows] == ["pending"] * 3
    assert files.specs["v.mp4"].hits == 0
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["disk"] == {"total": 1000 * GIB, "free": 5 * GIB, "min_free": 10 * GIB, "low": True}

    # 空间恢复后下次任务继续
    env.disk.free = 500 * GIB
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_completed"] == 3


async def test_network_error_after_5_consecutive(make_env, files):
    env = await make_env()
    await env.set_settings(concurrency=1)
    s = sec(1)
    ws = []
    for i in range(1, 9):
        files.add(f"n{i}.mp4", blob(2000, i), drops=[0] * 100)
        ws.append(video(aid(i), files.url(f"n{i}.mp4"), days_ago=i))
    env.engine.add_user(s, "博主", "1", ws)
    env.engine.page_size = 8
    await env.add_subs(s)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "network_error"
    assert run["works_failed"] == 0
    statuses = [r["status"] for r in await env.db.fetchall("SELECT status FROM works ORDER BY id")]
    assert statuses == ["pending"] * 8
    sub = await env.db.fetchone("SELECT backfill_done FROM subscriptions")
    assert sub["backfill_done"] == 0


async def test_fewer_than_5_connection_failures_mark_failed(make_env, files):
    env = await make_env()
    await env.set_settings(concurrency=1)
    s = sec(1)
    ws = []
    for i in range(1, 4):
        files.add(f"n{i}.mp4", blob(2000, i), drops=[0] * 100)
        ws.append(video(aid(i), files.url(f"n{i}.mp4"), days_ago=i))
    files.add("ok.mp4", blob(2000, 9))
    ws.append(video(aid(9), files.url("ok.mp4"), days_ago=9))
    env.engine.add_user(s, "博主", "1", ws)
    env.engine.page_size = 8
    await env.add_subs(s)
    run = await env.run_and_wait()
    assert run["status"] == "partial" and run["works_failed"] == 3 and run["works_completed"] == 1
    statuses = {r["aweme_id"]: r["status"] for r in await env.db.fetchall("SELECT aweme_id, status FROM works")}
    assert statuses == {aid(1): "failed", aid(2): "failed", aid(3): "failed", aid(9): "completed"}


async def test_single_subscription_error_continues(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "私密", "1", [])
    env.engine.profile_errors[sec(1)] = NotLoggedIn("私密账号")  # 只一个博主：不足以判定 Cookie 失效
    env.engine.add_user(sec(2), "正常", "2", [video(aid(2), files.url("v.mp4"))])
    await env.add_subs(sec(1), sec(2))
    run = await env.run_and_wait()
    assert run["status"] == "partial"
    assert [i["status"] for i in run["items"]] == ["failed", "completed"]
    sub1 = (await env.client.get(f"{API}/subscriptions", params={"q": ""})).json()
    errs = {s["sec_user_id"]: s["last_error"] for s in sub1["items"]}
    assert errs[sec(1)] == "私密账号" and errs[sec(2)] is None


async def test_single_subscription_not_logged_in_marks_invalid(make_env, files):
    """只有一个订阅时，接口明确返回未登录也能把 Cookie 标为失效（阈值取 min(2, 本次任务的博主数)）。"""
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    await env.add_subs(sec(1))
    env.engine.not_logged_in = True
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert (await env.client.get(f"{API}/dashboard")).json()["cookie"]["status"] == "invalid"
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] == "cookie_invalid"


async def test_single_subscription_not_logged_in_on_list(make_env, files):
    """主页正常、列表接口返回未登录（缺少作品字段）时同样生效。"""
    env = await make_env()
    env.engine.add_user(sec(1), "博主", "1", [])
    env.engine.page_errors[sec(1)] = {0: NotLoggedIn("作品列表接口缺少作品字段，Cookie 可能未登录或已失效")}
    await env.add_subs(sec(1))
    run = await env.run_and_wait()
    assert run["reason"] == "cookie_invalid"
    assert (await env.client.get(f"{API}/dashboard")).json()["cookie"]["status"] == "invalid"


async def test_single_subscription_empty_list_still_needs_2(make_env, files):
    """“列表为空”是推断，只有一个订阅时不标记失效（仍要求连续 2 个博主）。"""
    env = await make_env()
    env.engine.add_user(sec(1), "博主", "1", [], empty_list=True, aweme_count=10)
    await env.add_subs(sec(1))
    run = await env.run_and_wait()
    assert run["status"] == "partial" and run["reason"] is None
    assert (await env.client.get(f"{API}/dashboard")).json()["cookie"]["status"] != "invalid"


async def test_single_work_retry_not_logged_in_marks_invalid(make_env, files):
    """重试单个作品时详情接口返回未登录：本次任务只有 1 项，同样标记失效，作品保持 pending。"""
    env = await make_env()
    files.add("v.mp4", blob(1000, 1), fail_always=503)
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    await env.add_subs(sec(1))
    await env.run_and_wait()
    w = await env.work(aid(1))
    assert w["status"] == "failed"
    env.engine.not_logged_in = True
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    run = await env.wait_run(r.json()["run"]["id"])
    assert run["reason"] == "cookie_invalid"
    assert (await env.client.get(f"{API}/dashboard")).json()["cookie"]["status"] == "invalid"
    assert (await env.work(aid(1)))["status"] == "pending"
