"""/works/retry 接受不在任何未结束重试任务中的 pending 作品（02 v1.2），并保留 redownload 标记。"""

from __future__ import annotations

import asyncio

from tests.conftest import blob, sec, sha
from tests.fake_engine import video

API = "/api/v1"
BIG = 1_000_000


def aid(n: int) -> str:
    return f"7{n:018d}"


async def _wait_partial(env, name, timeout=20):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    part = env.ctx.config.tmp_dir / name
    while loop.time() < end:
        if part.exists() and part.stat().st_size > 100_000:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("没有出现部分下载的临时文件")


async def _cancel_retry_midway(env, wid):
    r = await env.client.post(f"{API}/works/retry", json={"ids": [wid]})
    assert r.json()["succeeded"] == [wid], r.json()
    run_id = r.json()["run"]["id"]
    await _wait_partial(env, f"{aid(1)}_0.part")
    assert (await env.client.post(f"{API}/runs/{run_id}/cancel")).status_code == 202
    assert (await env.wait_run(run_id))["status"] == "cancelled"


async def test_retry_pending_left_by_cancelled_retry_run(make_env, files):
    """重试任务被取消后，作品所属订阅已停用：pending 作品仍可手动重试。"""
    env = await make_env()
    spec = files.add("v.mp4", blob(BIG, 1), fail_always=503)
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    [sid] = await env.add_subs(sec(1))
    await env.run_and_wait()
    w = await env.work(aid(1))
    assert w["status"] == "failed"
    spec.fail_always, spec.delay, spec.chunk = None, 0.03, 32 * 1024
    await _cancel_retry_midway(env, w["id"])
    assert (await env.work(aid(1)))["status"] == "pending"
    assert (await env.client.patch(f"{API}/subscriptions/{sid}", json={"enabled": False})).status_code == 200

    spec.delay = 0
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    body = r.json()
    assert r.status_code == 200 and body["succeeded"] == [w["id"]] and body["failed"] == [], body
    run = await env.wait_run(body["run"]["id"])
    assert run["status"] == "completed"
    assert (await env.work(aid(1)))["status"] == "completed"


async def test_retry_pending_without_subscription(make_env, files):
    """作品的 subscription_id 为空（订阅已删除、保留记录）时，pending 作品也能重试。"""
    env = await make_env()
    files.add("v.mp4", blob(5000, 2))
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    [sid] = await env.add_subs(sec(1))
    await env.run_and_wait()
    assert (await env.client.delete(f"{API}/subscriptions/{sid}")).status_code == 204
    await env.db.execute("UPDATE works SET status='pending' WHERE aweme_id=?", (aid(1),))
    w = await env.work(aid(1))
    assert w["subscription_id"] is None
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    assert r.json()["succeeded"] == [w["id"]]
    assert (await env.wait_run(r.json()["run"]["id"]))["status"] == "completed"


async def test_retry_pending_keeps_redownload_flag(make_env, files):
    """重新下载被取消后作品为 pending + redownload=1；再次重试仍按重新下载处理：失败时旧文件保留、状态 completed。"""
    env = await make_env()
    old = blob(BIG, 3)
    spec = files.add("v.mp4", old)
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    [sid] = await env.add_subs(sec(1))
    await env.run_and_wait()
    w = await env.work(aid(1))
    rel = await env.db.scalar("SELECT rel_path FROM work_files WHERE work_id=?", (w["id"],))
    spec.data, spec.etag, spec.delay, spec.chunk = blob(BIG, 4), '"v2"', 0.03, 32 * 1024
    await _cancel_retry_midway(env, w["id"])
    w = await env.work(aid(1))
    assert w["status"] == "pending" and w["redownload"] == 1
    await env.client.patch(f"{API}/subscriptions/{sid}", json={"enabled": False})

    spec.delay, spec.fail_always = 0, 503
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    assert r.json()["succeeded"] == [w["id"]]
    await env.wait_run(r.json()["run"]["id"])
    w = await env.work(aid(1))
    assert w["status"] == "completed" and w["redownload"] == 0 and "已保留原文件" in w["error"]
    assert sha((env.ctx.config.download_dir / rel).read_bytes()) == sha(old)


async def test_retry_pending_already_in_unfinished_retry_run(make_env, files):
    """已在未结束的重试任务中的 pending 作品列入 failed，不重复创建任务。"""
    env = await make_env(start_worker=False)
    await env.add_subs(sec(1))
    sid = await env.db.scalar("SELECT id FROM subscriptions")
    await env.db.execute(
        "INSERT INTO works(aweme_id, subscription_id, title, type, published_at, status, folder, created_at) "
        "VALUES(?, ?, 't', 'video', '2026-01-01T00:00:00+00:00', 'failed', 'f', '2026-01-01T00:00:00+00:00')",
        (aid(1), sid))
    wid = (await env.work(aid(1)))["id"]
    r = await env.client.post(f"{API}/works/retry", json={"ids": [wid]})
    assert r.json()["succeeded"] == [wid]
    r = await env.client.post(f"{API}/works/retry", json={"ids": [wid]})
    body = r.json()
    assert body["succeeded"] == [] and body["run"] is None
    assert body["failed"] == [{"id": wid, "message": "作品已在等待中的重试任务里"}]
    assert await env.db.scalar("SELECT COUNT(*) FROM runs WHERE trigger='retry'") == 1
