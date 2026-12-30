"""A14：删除作品 / 重新下载 / 删除订阅的两种方式 / 409 / 批量删除含下载中作品。"""

from __future__ import annotations

import asyncio

from tests.conftest import blob, sec, sha
from tests.fake_engine import video

API = "/api/v1"


def aid(n: int) -> str:
    return f"7{n:018d}"


async def _setup(env, files, n=2, delay=0.0):
    s = sec(1)
    ws = []
    for i in range(1, n + 1):
        files.add(f"d{i}.mp4", blob(400_000 if delay else 50_000, i), delay=delay, chunk=8192 if delay else 16384)
        ws.append(video(aid(i), files.url(f"d{i}.mp4"), days_ago=i))
    env.engine.add_user(s, "博主", "1", ws)
    [sid] = await env.add_subs(s)
    return s, sid


async def _paths(env, aweme_id):
    w = await env.work(aweme_id)
    rows = await env.db.fetchall("SELECT rel_path FROM work_files WHERE work_id=?", (w["id"],))
    return [env.ctx.config.download_dir / r["rel_path"] for r in rows]


async def test_delete_work_not_redownloaded_and_redownload(make_env, files):
    env = await make_env()
    s, sid = await _setup(env, files)
    await env.run_and_wait()
    w1 = await env.work(aid(1))
    [p1] = await _paths(env, aid(1))
    cover = env.ctx.config.covers_dir / aid(1)
    assert p1.exists()

    r = await env.client.post(f"{API}/works/delete", json={"ids": [w1["id"], w1["id"], 9999]})
    assert r.json()["succeeded"] == [w1["id"]]
    assert r.json()["failed"] == [{"id": 9999, "message": "作品不存在"}]
    assert not p1.exists() and not cover.exists()
    w1 = await env.work(aid(1))
    assert w1["status"] == "deleted" and w1["size_bytes"] == 0
    r = await env.client.post(f"{API}/works/delete", json={"ids": [w1["id"]]})
    assert r.json()["failed"][0]["message"] == "作品已删除"
    # 列表默认不返回 deleted
    lst = (await env.client.get(f"{API}/works")).json()
    assert [x["aweme_id"] for x in lst["items"]] == [aid(2)]
    lst = (await env.client.get(f"{API}/works", params={"status": "deleted"})).json()
    assert [x["aweme_id"] for x in lst["items"]] == [aid(1)]

    # 以后不再自动下载（含已回填后从头扫描的情况）
    hits = files.specs["d1.mp4"].hits
    await env.db.execute("UPDATE subscriptions SET backfill_done=0")
    await env.run_and_wait()
    assert files.specs["d1.mp4"].hits == hits and (await env.work(aid(1)))["status"] == "deleted"

    # 重新下载已删除的作品
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w1["id"]]})
    await env.wait_run(r.json()["run"]["id"])
    assert (await env.work(aid(1)))["status"] == "completed"
    assert (await _paths(env, aid(1)))[0].exists()


async def test_redownload_completed_success_and_failure(make_env, files):
    env = await make_env()
    await _setup(env, files)
    await env.run_and_wait()
    w2 = await env.work(aid(2))
    [p_old] = await _paths(env, aid(2))
    old_hash = sha(p_old.read_bytes())

    # 成功：替换为新内容
    files.specs["d2.mp4"].data = blob(60_000, 222)
    files.specs["d2.mp4"].etag = '"v2"'
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w2["id"]]})
    assert r.json()["succeeded"] == [w2["id"]]
    await env.wait_run(r.json()["run"]["id"])
    w2 = await env.work(aid(2))
    [p_new] = await _paths(env, aid(2))
    assert w2["status"] == "completed" and w2["error"] is None and w2["redownload"] == 0
    assert sha(p_new.read_bytes()) == sha(blob(60_000, 222)) != old_hash
    assert w2["size_bytes"] == 60_000

    # 失败：仍为 completed，旧文件保留，error 记录原因
    files.specs["d2.mp4"].fail_always = 500
    before = sha(p_new.read_bytes())
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w2["id"]]})
    run = await env.wait_run(r.json()["run"]["id"])
    w2 = await env.work(aid(2))
    assert w2["status"] == "completed" and "重新下载失败" in w2["error"] and w2["redownload"] == 0
    assert p_new.exists() and sha(p_new.read_bytes()) == before
    assert run["items"][0]["status"] == "failed"
    api = (await env.client.get(f"{API}/works/{w2['id']}")).json()
    assert api["status"] == "completed" and api["error"]


async def test_delete_subscription_keep_files_and_resubscribe(make_env, files):
    env = await make_env()
    s, sid = await _setup(env, files)
    await env.run_and_wait()
    paths = await _paths(env, aid(1)) + await _paths(env, aid(2))
    r = await env.client.delete(f"{API}/subscriptions/{sid}")
    assert r.status_code == 204
    rows = await env.db.fetchall("SELECT subscription_id, author_name, status FROM works")
    assert all(r["subscription_id"] is None and r["author_name"] == "博主" and r["status"] == "completed"
               for r in rows)
    assert all(p.exists() for p in paths)
    # 重新订阅：按作者重新关联
    [sid2] = await env.add_subs(s)
    rows = await env.db.fetchall("SELECT subscription_id FROM works")
    assert {r["subscription_id"] for r in rows} == {sid2}
    sub = (await env.client.get(f"{API}/subscriptions/{sid2}")).json()
    assert sub["counts"]["completed"] == 2
    hits = files.specs["d1.mp4"].hits
    await env.run_and_wait()
    assert files.specs["d1.mp4"].hits == hits  # 已完成的不会重下


async def test_delete_subscription_with_files(make_env, files):
    env = await make_env()
    s, sid = await _setup(env, files)
    await env.run_and_wait()
    paths = await _paths(env, aid(1)) + await _paths(env, aid(2))
    folder = paths[0].parent
    r = await env.client.delete(f"{API}/subscriptions/{sid}", params={"delete_files": "true"})
    assert r.status_code == 204
    assert await env.db.scalar("SELECT COUNT(*) FROM works") == 0
    assert not any(p.exists() for p in paths) and not folder.exists()
    assert not (env.ctx.config.covers_dir / aid(1)).exists()


async def test_delete_processing_subscription_409_and_downloading_work(make_env, files):
    env = await make_env()
    await env.set_settings(concurrency=1)
    s, sid = await _setup(env, files, n=2, delay=0.03)
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    for _ in range(500):
        w = await env.work(aid(1))
        if w is not None and w["status"] == "downloading":
            break
        await asyncio.sleep(0.01)
    else:
        raise AssertionError("作品未进入下载状态")
    r = await env.client.delete(f"{API}/subscriptions/{sid}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "busy"
    w2 = await env.work(aid(2))
    r = await env.client.post(f"{API}/works/delete", json={"ids": [w["id"], w2["id"]]})
    body = r.json()
    assert {"id": w["id"], "message": "作品正在下载，无法删除"} in body["failed"]
    assert body["succeeded"] == [w2["id"]]  # pending 的可以删
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    assert r.json()["failed"] == [{"id": w["id"], "message": "作品正在下载"}] and r.json()["run"] is None
    await env.wait_run(run_id)
    assert (await env.work(aid(2)))["status"] == "deleted"
    assert (await env.client.delete(f"{API}/subscriptions/{sid}")).status_code == 204


async def test_delete_races_with_worker_claim(make_env, files, monkeypatch):
    """删除先用带状态条件的 UPDATE 抢占，再删文件：删文件期间 worker 无法再把作品改为 downloading。"""
    import app.api.works as works_api

    env = await make_env()
    await _setup(env, files, n=1)
    await env.run_and_wait()
    w = await env.work(aid(1))
    await env.db.execute("UPDATE works SET status='pending' WHERE id=?", (w["id"],))  # 例如等待重新下载
    [p] = await _paths(env, aid(1))
    orig = works_api.delete_work_files
    claimed = []

    async def racing_delete_files(ctx, work):
        # 删文件的过程中 worker 正好开始处理这个作品（与 worker 相同的条件抢占）
        claimed.append(await ctx.db.execute_rc(
            "UPDATE works SET status='downloading' WHERE id=? AND status='pending'", (work["id"],)))
        await orig(ctx, work)

    monkeypatch.setattr(works_api, "delete_work_files", racing_delete_files)
    r = await env.client.post(f"{API}/works/delete", json={"ids": [w["id"]]})
    assert r.json()["succeeded"] == [w["id"]]
    assert claimed == [0]  # 删除已先抢占，worker 抢不到
    assert (await env.work(aid(1)))["status"] == "deleted" and not p.exists()


async def test_worker_skips_work_deleted_before_claim(make_env, files, monkeypatch):
    """worker 用 status='pending' 条件把作品改为 downloading；作品刚被删除时不会下载。"""
    env = await make_env()
    await _setup(env, files, n=1)
    worker = env.ctx.worker
    orig = worker._download_work_inner

    async def delete_first(state, wid, rw, item_id):
        # 模拟用户在 worker 读到 pending 之后、改为 downloading 之前删除了作品
        real_fetchone = env.db.fetchone

        async def fetchone_then_delete(sql, params=()):
            row = await real_fetchone(sql, params)
            if sql.startswith("SELECT * FROM works WHERE id="):
                env.db.fetchone = real_fetchone
                await env.client.post(f"{API}/works/delete", json={"ids": [wid]})
            return row

        env.db.fetchone = fetchone_then_delete
        try:
            await orig(state, wid, rw, item_id)
        finally:
            env.db.fetchone = real_fetchone

    monkeypatch.setattr(worker, "_download_work_inner", delete_first)
    run = await env.run_and_wait()
    assert (await env.work(aid(1)))["status"] == "deleted"
    assert files.specs["d1.mp4"].hits == 0 and run["works_completed"] == 0
