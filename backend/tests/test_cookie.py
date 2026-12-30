"""Cookie 接口（多个、只写不读）与检测。1.0.0 的 A2 接口部分 + 1.1.0 F2、F6。"""

from __future__ import annotations

import asyncio

from app.engine import RequestFailed
from tests.conftest import COOKIE, blob, sec
from tests.fake_engine import video

API = "/api/v1"
ITEM_KEYS = {"id", "name", "enabled", "status", "active", "logged_in", "masked", "cooldown_until", "updated_at",
             "checked_at", "last_used_at", "message"}
SUMMARY_KEYS = {"status", "total", "enabled", "invalid", "active", "message"}


async def _summary(env) -> dict:
    return (await env.client.get(f"{API}/dashboard")).json()["cookie"]


async def test_cookie_write_only(make_env):
    """1.0.0 test_cookie_write_only 改为 /cookies：格式校验、掩码、不返回明文。"""
    env = await make_env(cookie=None)
    r = await env.client.get(f"{API}/cookies")
    assert r.json() == {"items": [], "pending_apply": False}
    s = await _summary(env)
    assert set(s) == SUMMARY_KEYS
    assert s == {"status": "missing", "total": 0, "enabled": 0, "invalid": 0, "active": None, "message": None}
    for bad in ("", "   ", "no equals sign", "中文=值", "a="):
        r = await env.client.post(f"{API}/cookies", json={"cookie": bad})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_cookie", bad
    r = await env.client.post(f"{API}/cookies", json={"cookie": "Cookie: " + COOKIE + "\n"})
    assert r.status_code == 201
    info = r.json()
    assert set(info) == ITEM_KEYS
    assert info["status"] == "unverified" and info["logged_in"] is True and info["active"] is True
    assert info["masked"] == "sessionid_ss=abcd****" and info["name"] == "Cookie 1"
    assert info["updated_at"].endswith("+08:00") and info["cooldown_until"] is None
    assert "secretvalue" not in r.text
    r = await env.client.get(f"{API}/cookies")
    assert "secretvalue" not in r.text and r.json()["items"][0]["masked"] == "sessionid_ss=abcd****"
    r = await env.client.patch(f"{API}/cookies/{info['id']}", json={"cookie": "foo=barbaz"})
    assert r.json()["logged_in"] is False and r.json()["masked"] == "foo=barb****"
    assert (await env.client.delete(f"{API}/cookies/{info['id']}")).status_code == 204
    assert (await _summary(env))["status"] == "missing"
    assert (await env.client.delete(f"{API}/cookies/{info['id']}")).status_code == 404


async def test_cookie_crud_limits_order(make_env):
    """F2：增删改、启停、排序；上限、重复、格式错误、名称长度的提示。"""
    env = await make_env(cookie=None)
    c = env.client
    ids = []
    for i in range(10):
        r = await c.post(f"{API}/cookies", json={"cookie": f"sessionid_ss=value{i:04d}xx"})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    names = [x["name"] for x in (await c.get(f"{API}/cookies")).json()["items"]]
    assert names == [f"Cookie {i}" for i in range(1, 11)]
    r = await c.post(f"{API}/cookies", json={"cookie": "sessionid_ss=onemore11"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "limit_reached"
    await c.delete(f"{API}/cookies/{ids[9]}")
    ids.pop()
    # 内容相同
    r = await c.post(f"{API}/cookies", json={"cookie": "sessionid_ss=value0000xx"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "cookie_exists"
    r = await c.patch(f"{API}/cookies/{ids[1]}", json={"cookie": "  sessionid_ss=value0000xx "})
    assert r.status_code == 409 and r.json()["error"]["code"] == "cookie_exists"
    # 名称：1–30 字，可重复
    for bad in ("", "   ", "x" * 31):
        r = await c.post(f"{API}/cookies", json={"name": bad, "cookie": "a=bcdefgh"})
        assert r.status_code == 422 and "name" in r.json()["error"]["fields"], bad
    r = await c.post(f"{API}/cookies", json={"name": "Cookie 1", "cookie": "a=bcdefgh"})
    assert r.status_code == 201 and r.json()["name"] == "Cookie 1"
    ids.append(r.json()["id"])
    r = await c.patch(f"{API}/cookies/{ids[0]}", json={"name": "x" * 30})
    assert r.status_code == 200 and r.json()["name"] == "x" * 30
    r = await c.patch(f"{API}/cookies/{ids[0]}", json={"cookie": "中文=值"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_cookie"
    r = await c.patch(f"{API}/cookies/999", json={"name": "a"})
    assert r.status_code == 404
    # 启停：active 跟着走
    items = (await c.get(f"{API}/cookies")).json()["items"]
    assert [x["active"] for x in items].count(True) == 1 and items[0]["active"]
    r = await c.patch(f"{API}/cookies/{ids[0]}", json={"enabled": False})
    assert r.json()["enabled"] is False and r.json()["active"] is False
    items = (await c.get(f"{API}/cookies")).json()["items"]
    assert items[1]["active"] is True
    # 排序：必须恰好包含全部 id
    new_order = list(reversed(ids))
    r = await c.put(f"{API}/cookies/order", json={"ids": new_order})
    assert r.status_code == 200 and [x["id"] for x in r.json()["items"]] == new_order
    assert r.json()["items"][0]["active"] is True
    for bad in (new_order[:-1], new_order + [999], new_order[:-1] + [new_order[0]], []):
        r = await c.put(f"{API}/cookies/order", json={"ids": bad})
        assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error", bad
    assert [x["id"] for x in (await c.get(f"{API}/cookies")).json()["items"]] == new_order
    # 全部停用：missing，不能手动创建任务
    for i in ids:
        await c.patch(f"{API}/cookies/{i}", json={"enabled": False})
    assert (await _summary(env))["status"] == "missing"
    assert (await _summary(env))["total"] == 10
    r = await c.post(f"{API}/runs")
    assert r.status_code == 409 and r.json()["error"]["code"] == "cookie_missing"


async def test_cookie_change_content_resets_status_and_cooldown(make_env):
    env = await make_env()
    cid = (await env.client.get(f"{API}/cookies")).json()["items"][0]["id"]
    await env.db.execute("UPDATE cookies SET status='invalid', message='x', cooldown_until=? WHERE id=?",
                         ("2099-01-01T00:00:00+00:00", cid))
    r = await env.client.get(f"{API}/cookies")
    assert r.json()["items"][0]["cooldown_until"].startswith("2099-01-01T08:00")
    r = await env.client.patch(f"{API}/cookies/{cid}", json={"name": "改名"})
    assert r.json()["status"] == "invalid"  # 只改名不影响状态
    r = await env.client.patch(f"{API}/cookies/{cid}", json={"cookie": "sessionid_ss=brandnew999"})
    assert r.json()["status"] == "unverified" and r.json()["cooldown_until"] is None and r.json()["message"] is None


async def test_cookie_check(make_env):
    env = await make_env(cookie=None)
    r = await env.client.post(f"{API}/cookies/1/check")
    assert r.status_code == 404
    cid = (await env.client.post(f"{API}/cookies", json={"cookie": COOKIE})).json()["id"]

    r = await env.client.post(f"{API}/cookies/{cid}/check")
    assert r.status_code == 200 and r.json()["status"] == "unverified" and "订阅" in r.json()["message"]

    s = sec(1)
    env.engine.add_user(s, "博主一", "1001", [video("7000000000000000001", "http://127.0.0.1:1/x")])
    await env.add_subs(s)
    r = await env.client.post(f"{API}/cookies/{cid}/check")
    assert r.json()["status"] == "valid" and r.json()["checked_at"]
    assert env.engine.cookie == COOKIE

    env.engine.not_logged_in = True
    r = await env.client.post(f"{API}/cookies/{cid}/check")
    assert r.json()["status"] == "invalid"
    env.engine.not_logged_in = False

    env.engine.users[s].empty_list = True
    r = await env.client.post(f"{API}/cookies/{cid}/check")
    assert r.json()["status"] == "invalid" and "1 个作品" in r.json()["message"]
    env.engine.users[s].empty_list = False

    env.engine.profile_errors[s] = RequestFailed("网络不通")
    r = await env.client.post(f"{API}/cookies/{cid}/check")
    assert r.json()["status"] == "invalid" and "网络不通" in r.json()["message"]  # 网络错误不改变状态
    env.engine.profile_errors.clear()

    # 停用的也可以检测；检测通过时清除冷却
    await env.client.patch(f"{API}/cookies/{cid}", json={"enabled": False})
    await env.db.execute("UPDATE cookies SET cooldown_until='2099-01-01T00:00:00+00:00' WHERE id=?", (cid,))
    r = await env.client.post(f"{API}/cookies/{cid}/check")
    assert r.json()["status"] == "valid" and r.json()["enabled"] is False and r.json()["cooldown_until"] is None


async def test_cookie_check_busy(make_env):
    env = await make_env(start_worker=False)
    s = sec(1)
    env.engine.add_user(s, "博主一", "1001", [])
    await env.add_subs(s)
    r = await env.client.post(f"{API}/runs")
    assert r.status_code == 201
    r = await env.client.post(f"{API}/cookies/1/check")
    assert r.status_code == 409 and r.json()["error"]["code"] == "busy"


async def test_cookie_check_concurrent_busy(make_env, monkeypatch):
    """另一个检测进行中返回 409 busy。"""
    env = await make_env()
    await env.client.post(f"{API}/cookies", json={"cookie": "sessionid_ss=second2222"})
    env.engine.add_user(sec(1), "博主", "1", [])
    await env.add_subs(sec(1))
    gate = asyncio.Event()
    orig = env.engine.get_profile

    async def slow(s):  # noqa: ANN001, ANN202
        await gate.wait()
        return await orig(s)

    monkeypatch.setattr(env.engine, "get_profile", slow)
    first = asyncio.create_task(env.client.post(f"{API}/cookies/1/check"))
    for _ in range(100):
        if env.ctx.worker._check_lock.locked():
            break
        await asyncio.sleep(0.01)
    r = await env.client.post(f"{API}/cookies/2/check")
    assert r.status_code == 409 and r.json()["error"]["code"] == "busy"
    gate.set()
    assert (await first).status_code == 200


async def test_cookie_update_during_run_is_pending(make_env, files):
    """1.0.0 同名测试：任务运行中更换正在使用的 Cookie 的内容，当前任务继续用旧值，下个任务用新值。"""
    env = await make_env()
    s = sec(1)
    files.add("slow.mp4", b"x" * 400_000, delay=0.02, chunk=8192)
    env.engine.add_user(s, "博主一", "1001", [video("7000000000000000001", files.url("slow.mp4"))])
    await env.add_subs(s)
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    for _ in range(200):
        if env.ctx.worker.busy and env.engine.cookie:
            break
        await asyncio.sleep(0.01)
    r = await env.client.patch(f"{API}/cookies/1", json={"cookie": "sessionid_ss=newvalue999; x=1"})
    assert r.json()["status"] == "unverified" and r.json()["active"] is True
    assert (await env.client.get(f"{API}/cookies")).json()["pending_apply"] is True
    assert env.engine.cookie == COOKIE  # 当前任务继续使用旧值
    run = await env.wait_run(run_id)
    assert run["status"] == "completed"
    # 任务结果没有写到改过内容的 Cookie 上
    item = (await env.client.get(f"{API}/cookies")).json()
    assert item["pending_apply"] is False and item["items"][0]["status"] == "unverified"
    await env.run_and_wait()
    assert env.engine.cookie == "sessionid_ss=newvalue999; x=1"
    assert (await env.client.get(f"{API}/cookies")).json()["items"][0]["status"] == "valid"


async def _start_slow_run(env, files, n_subs: int = 1):
    files.add("slow.mp4", blob(400_000, 3), delay=0.02, chunk=8192)
    for i in range(1, n_subs + 1):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(f"70000000000000000{i:02d}", files.url("slow.mp4"))])
    await env.add_subs(*(sec(i) for i in range(1, n_subs + 1)))
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    for _ in range(300):
        if env.ctx.worker.busy and env.ctx.worker.state is not None and env.ctx.progress_active():
            break
        await asyncio.sleep(0.01)
    return run_id


async def test_disable_or_delete_active_cookie_during_run(make_env, files):
    """F6：任务中停用、删除正在使用的 Cookie：当前任务继续用旧值完成，下个任务换用其他 Cookie。"""
    env = await make_env()
    env.ctx.progress_active = lambda: bool(env.ctx.worker.progress and env.ctx.worker.progress.active)
    c2 = (await env.client.post(f"{API}/cookies", json={"name": "备用", "cookie": "sessionid_ss=backup22222"})).json()
    run_id = await _start_slow_run(env, files, n_subs=2)
    r = await env.client.patch(f"{API}/cookies/1", json={"enabled": False})
    assert r.status_code == 200 and r.json()["active"] is True  # 当前任务仍在用它
    lst = (await env.client.get(f"{API}/cookies")).json()
    assert lst["pending_apply"] is True
    assert (await env.client.delete(f"{API}/cookies/1")).status_code == 204
    lst = (await env.client.get(f"{API}/cookies")).json()
    assert lst["pending_apply"] is True and [x["active"] for x in lst["items"]] == [False]
    assert (await _summary(env))["active"] is None
    run = await env.wait_run(run_id)
    assert run["status"] == "completed" and run["works_completed"] == 2
    assert {c for k, _s, c in env.engine.calls if k == "pages"} == {COOKIE}
    lst = (await env.client.get(f"{API}/cookies")).json()
    assert lst["pending_apply"] is False and lst["items"][0]["id"] == c2["id"] and lst["items"][0]["active"]
    assert lst["items"][0]["status"] == "unverified"  # 旧 Cookie 的结果没有写到别的 Cookie 上
    env.engine.calls.clear()
    await env.run_and_wait()
    assert {c for _k, _s, c in env.engine.calls} == {"sessionid_ss=backup22222"}


async def test_cookie_check_timeout_keeps_status(make_env, monkeypatch):
    """网络不通时检测要在约定时间内返回，且不把 Cookie 误标为失效。"""
    env = await make_env()
    env.engine.add_user(sec(1), "博主", "1", [])
    await env.add_subs(sec(1))

    async def hang(_sec):  # noqa: ANN001, ANN202
        await asyncio.sleep(60)

    monkeypatch.setattr("app.worker.CHECK_TIMEOUT", 0.05)
    monkeypatch.setattr(env.engine, "get_profile", hang)
    r = await env.client.post(f"{API}/cookies/1/check")
    assert r.status_code == 200
    assert r.json()["status"] == "unverified" and "超时" in r.json()["message"]
