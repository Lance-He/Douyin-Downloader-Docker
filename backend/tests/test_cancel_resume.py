"""A12（进程内）：取消、优雅停止后重启续跑。强制结束进程的验证见 test_process.py。"""

from __future__ import annotations

import asyncio

from tests.conftest import blob, sec, sha
from tests.fake_engine import gallery, video

API = "/api/v1"
BIG = 1_000_000


def aid(n: int) -> str:
    return f"7{n:018d}"


async def _wait_partial(env, files, name, timeout=20):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    part = env.ctx.config.tmp_dir / name
    while loop.time() < end:
        if part.exists() and part.stat().st_size > 100_000:
            return part
        await asyncio.sleep(0.02)
    raise AssertionError("没有出现部分下载的临时文件")


async def test_cancel_keeps_part_and_resumes(make_env, files):
    env = await make_env()
    await env.set_settings(concurrency=1)
    data = blob(BIG, 5)
    spec = files.add("big.mp4", data, delay=0.03, chunk=32 * 1024)
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("big.mp4"))])
    await env.add_subs(sec(1))
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    await _wait_partial(env, files, f"{aid(1)}_0.part")
    r = await env.client.post(f"{API}/runs/{run_id}/cancel")
    assert r.status_code == 202
    run = await env.wait_run(run_id)
    assert run["status"] == "cancelled" and run["cancelling"] is False
    assert (await env.work(aid(1)))["status"] == "pending"
    part = env.ctx.config.tmp_dir / f"{aid(1)}_0.part"
    assert part.exists() and 0 < part.stat().st_size < BIG
    kept = part.stat().st_size
    sub = (await env.client.get(f"{API}/subscriptions")).json()["items"][0]
    assert sub["last_checked_at"] is None and sub["state"] == "backfilling"  # 已有作品入库，不再显示“未处理”
    r = await env.client.post(f"{API}/runs/{run_id}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_state"

    spec.delay = 0
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    assert spec.ranges_seen[-1] != "bytes=0-"  # 续传
    assert run["bytes_downloaded"] == BIG - kept  # 已有的 offset 不重复统计
    logs = (await env.client.get(f"{API}/runs/{run['id']}/logs")).json()["items"]
    assert sum(x["message"].startswith("下载完成：") for x in logs) == 1
    w = await env.work(aid(1))
    rel = await env.db.scalar("SELECT rel_path FROM work_files WHERE work_id=?", (w["id"],))
    assert sha((env.ctx.config.download_dir / rel).read_bytes()) == sha(data)
    assert not part.exists()


async def test_cancel_queued_run(make_env):
    env = await make_env(start_worker=False)
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    assert r.status_code == 201 and r.json()["status"] == "queued"
    r2 = await env.client.post(f"{API}/runs")
    assert r2.status_code == 200 and r2.json()["id"] == run_id  # 已有未结束的全量任务
    r = await env.client.post(f"{API}/runs/{run_id}/cancel")
    assert r.status_code == 202 and r.json()["status"] == "cancelled"
    r = await env.client.post(f"{API}/runs")
    assert r.status_code == 201 and r.json()["id"] != run_id


async def test_graceful_stop_then_resume(make_env, files):
    env = await make_env(name="g")
    await env.set_settings(concurrency=1)
    data = [blob(BIG, 10), blob(50_000, 11)]
    files.add("g1.mp4", data[0], delay=0.03, chunk=32 * 1024)
    files.add("g2.mp4", data[1])
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("g1.mp4"), days_ago=0),
                                              video(aid(2), files.url("g2.mp4"), days_ago=1)])
    await env.add_subs(sec(1))
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    await _wait_partial(env, files, f"{aid(1)}_0.part")
    t0 = asyncio.get_running_loop().time()
    await env.ctx.stop()
    assert asyncio.get_running_loop().time() - t0 < 10  # 10 秒内停止并保存状态
    files.specs["g1.mp4"].delay = 0

    env2 = await make_env(engine=env.engine, name="g", login=False)
    await env2.client.post(f"{API}/auth/login", json={"password": "correct-horse-1"})
    old = (await env2.client.get(f"{API}/runs/{run_id}")).json()
    assert old["status"] == "interrupted"
    runs = (await env2.client.get(f"{API}/runs")).json()["items"]
    resume = runs[0]
    assert resume["trigger"] == "resume" and resume["id"] > run_id
    done = await env2.wait_run(resume["id"])
    assert done["status"] == "completed" and done["works_completed"] == 2
    assert files.specs["g1.mp4"].ranges_seen[-1] != "bytes=0-"
    for n, d in ((1, data[0]), (2, data[1])):
        w = await env2.work(aid(n))
        rel = await env2.db.scalar("SELECT rel_path FROM work_files WHERE work_id=?", (w["id"],))
        assert sha((env2.ctx.config.download_dir / rel).read_bytes()) == sha(d)


async def test_logs_incremental(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("v.mp4"))])
    await env.add_subs(sec(1))
    run = await env.run_and_wait()
    r = await env.client.get(f"{API}/runs/{run['id']}/logs", params={"limit": 2})
    body = r.json()
    assert len(body["items"]) == 2 and body["has_more"] is True
    assert set(body["items"][0]) == {"id", "time", "level", "message"}
    r2 = await env.client.get(f"{API}/runs/{run['id']}/logs", params={"after": body["last_id"]})
    b2 = r2.json()
    assert b2["items"][0]["id"] > body["last_id"] and b2["has_more"] is False
    r3 = await env.client.get(f"{API}/runs/{run['id']}/logs", params={"after": b2["last_id"]})
    assert r3.json() == {"items": [], "last_id": b2["last_id"], "has_more": False}
    assert (await env.client.get(f"{API}/runs/{run['id']}/logs", params={"limit": 501})).status_code == 422
    lst = (await env.client.get(f"{API}/runs", params={"status": "completed"})).json()
    assert lst["total"] == 1
    msgs = [x["message"] for x in body["items"] + b2["items"]]
    assert msgs[-1] == "任务结束：全部完成，完成 1 个，失败 0 个"


async def test_keep_only_100_runs(make_env):
    env = await make_env()
    for _ in range(105):
        r = await env.client.post(f"{API}/runs")
        await env.wait_run(r.json()["id"])
    assert await env.db.scalar("SELECT COUNT(*) FROM runs") == 100
    assert await env.db.scalar("SELECT MIN(id) FROM runs") == 6
    assert await env.db.scalar("SELECT COUNT(*) FROM run_logs WHERE run_id < 6") == 0


async def test_cancelled_gallery_redownload_then_retry(make_env, files):
    """A8：重新下载图集时中途取消，已下完的几张留在临时目录（已完整、未入库），再次重试能正常完成。"""
    env = await make_env()
    imgs, datas = [], []
    for i in range(3):
        data = b"\xff\xd8\xff" + blob(BIG if i == 1 else 5000, 60 + i)
        datas.append(data)
        files.add(f"rg{i}.jpeg", data, content_type="image/jpeg")
        imgs.append(files.url(f"rg{i}.jpeg"))
    env.engine.add_user(sec(1), "图集博主", "1", [gallery(aid(1), imgs, title="三张图")])
    await env.add_subs(sec(1))
    assert (await env.run_and_wait())["status"] == "completed"
    w = await env.work(aid(1))

    files.specs["rg1.jpeg"].delay = 0.03
    files.specs["rg1.jpeg"].chunk = 32 * 1024
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    run_id = r.json()["run"]["id"]
    await _wait_partial(env, files, f"{aid(1)}_1.part")
    assert (env.ctx.config.tmp_dir / f"{aid(1)}_0.part").stat().st_size == len(datas[0])  # 第 1 张已完整
    assert (await env.client.post(f"{API}/runs/{run_id}/cancel")).status_code == 202
    assert (await env.wait_run(run_id))["status"] == "cancelled"
    w = await env.work(aid(1))
    assert w["status"] == "pending" and w["redownload"] == 1

    files.specs["rg1.jpeg"].delay = 0
    file_reqs0 = [x for x in files.specs["rg0.jpeg"].ranges_seen if x]  # 不含封面请求（无 Range）
    run = await env.run_and_wait()  # 订阅仍启用，pending 作品在扫描中出现，继续重新下载
    assert run["status"] == "completed", run
    w = await env.work(aid(1))
    assert w["status"] == "completed" and w["error"] is None and w["redownload"] == 0
    assert [x for x in files.specs["rg0.jpeg"].ranges_seen if x] == file_reqs0  # 完整的临时文件直接使用
    rows = await env.db.fetchall("SELECT idx, rel_path FROM work_files WHERE work_id=? ORDER BY idx", (w["id"],))
    for row, data in zip(rows, datas):
        assert sha((env.ctx.config.download_dir / row["rel_path"]).read_bytes()) == sha(data)
    assert list(env.ctx.config.tmp_dir.glob(f"{aid(1)}_*")) == []


def _slow_finalize(monkeypatch, worker):
    """让收尾阶段（_finalize）变慢，便于在收尾期间发出取消请求。"""
    entered = asyncio.Event()
    orig = worker._finalize

    async def slow(*args, **kwargs):
        entered.set()
        await asyncio.sleep(0.3)
        return await orig(*args, **kwargs)

    monkeypatch.setattr(worker, "_finalize", slow)
    return entered


async def test_cancel_during_finalize_does_not_leave_running(make_env, files, monkeypatch):
    """收尾不可被取消打断：任务正在 _finalize 时再取消，任务仍能正常结束，不会永久停在 running。"""
    env = await make_env()
    await env.set_settings(concurrency=1)
    spec = files.add("f.mp4", blob(BIG, 7), delay=0.03, chunk=32 * 1024)
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("f.mp4"))])
    await env.add_subs(sec(1))
    entered = _slow_finalize(monkeypatch, env.ctx.worker)
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await _wait_partial(env, files, f"{aid(1)}_0.part")
    assert (await env.client.post(f"{API}/runs/{run_id}/cancel")).status_code == 202
    await asyncio.wait_for(entered.wait(), 10)
    r = await env.client.post(f"{API}/runs/{run_id}/cancel")  # 重复取消，且发生在收尾期间
    assert r.status_code == 202 and r.json()["cancelling"] is True
    run = await env.wait_run(run_id, timeout=10)
    assert run["status"] == "cancelled" and run["finished_at"] is not None
    assert (await env.work(aid(1)))["status"] == "pending"
    logs = [x["message"] for x in (await env.client.get(f"{API}/runs/{run_id}/logs")).json()["items"]]
    assert logs.count("任务已取消") == 1 and any(m.startswith("任务结束：已取消") for m in logs)
    assert not any(e in m for m in logs for e in ("cancelled", "completed", "partial", "interrupted"))
    # 之后的任务照常执行
    spec.delay = 0
    assert (await env.run_and_wait())["status"] == "completed"


async def test_cancel_after_body_done_keeps_result(make_env, files, monkeypatch):
    """任务内容已全部完成、正在收尾时收到取消：收尾照常写完，结果保持 completed。"""
    env = await make_env()
    files.add("q.mp4", blob(1000, 8))
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("q.mp4"))])
    await env.add_subs(sec(1))
    entered = _slow_finalize(monkeypatch, env.ctx.worker)
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await asyncio.wait_for(entered.wait(), 10)
    assert (await env.client.post(f"{API}/runs/{run_id}/cancel")).status_code == 202
    run = await env.wait_run(run_id, timeout=10)
    assert run["status"] == "completed" and run["works_completed"] == 1


async def test_repeated_cancel_is_idempotent(make_env, files):
    """并发、重复取消只生效一次。"""
    env = await make_env()
    await env.set_settings(concurrency=1)
    files.add("i.mp4", blob(BIG, 9), delay=0.03, chunk=32 * 1024)
    env.engine.add_user(sec(1), "博主", "1", [video(aid(1), files.url("i.mp4"))])
    await env.add_subs(sec(1))
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    await _wait_partial(env, files, f"{aid(1)}_0.part")
    rs = await asyncio.gather(*[env.client.post(f"{API}/runs/{run_id}/cancel") for _ in range(5)])
    assert all(r.status_code == 202 for r in rs)
    run = await env.wait_run(run_id, timeout=10)
    assert run["status"] == "cancelled"
    logs = [x["message"] for x in (await env.client.get(f"{API}/runs/{run_id}/logs")).json()["items"]]
    assert logs.count("任务已取消") == 1
