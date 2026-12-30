"""A4–A9：历史回填、置顶、重试、图集部分失败、续传、403 刷新地址。"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from app.engine import RequestFailed
from app.timeutil import to_db
from tests.conftest import blob, sec, sha
from tests.fake_engine import gallery, video

API = "/api/v1"
RUN_KEYS = {"id", "trigger", "status", "cancelling", "reason", "message", "subscriptions_total",
            "subscriptions_done", "works_found", "works_completed", "works_failed", "bytes_downloaded",
            "created_at", "started_at", "finished_at"}
DETAIL_KEYS = RUN_KEYS | {"current_subscription", "speed_bps", "active_files", "items"}
WORK_KEYS = {"id", "aweme_id", "subscription_id", "author_name", "title", "type", "status", "published_at",
             "downloaded_at", "duration", "file_count", "size_bytes", "cover_url", "share_url", "error"}


def aid(n: int) -> str:
    return f"7{n:018d}"


def make_videos(files, prefix: str, ids: list[int], size: int = 20_000):
    works = []
    for n in ids:
        data = blob(size, n)
        files.add(f"{prefix}{n}.mp4", data)
        works.append(video(aid(n), files.url(f"{prefix}{n}.mp4"), title=f"作品{n}", days_ago=n))
    return works


async def test_backfill_interrupt_and_incremental(make_env, files):
    """A4：首次下载全部历史；中途出错后再次运行能补齐；之后只下载新增。"""
    env = await make_env()
    s = sec(1)
    files.add("cover.jpg", b"\xff\xd8\xff" + b"c" * 500, content_type="image/jpeg")
    works = make_videos(files, "a", list(range(1, 8)))
    for w in works:
        w.cover_url = files.url("cover.jpg")
    env.engine.add_user(s, "博主一", "1001", works)
    env.engine.page_errors[s] = {1: RequestFailed("列表请求重试耗尽")}
    [sid] = await env.add_subs(s)

    run = await env.run_and_wait()
    assert set(run) == DETAIL_KEYS
    assert run["status"] == "partial" and run["works_completed"] == 3
    sub = await env.db.fetchone("SELECT * FROM subscriptions WHERE id=?", (sid,))
    assert sub["backfill_done"] == 0 and "重试耗尽" in sub["last_error"]
    assert sub["nickname"] == "博主一" and sub["folder"] == "博主一_1001"
    assert run["items"][0]["status"] == "failed" and run["items"][0]["completed"] == 3

    env.engine.page_errors.clear()
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_completed"] == 4 and run["works_found"] == 4
    sub = await env.db.fetchone("SELECT * FROM subscriptions WHERE id=?", (sid,))
    assert sub["backfill_done"] == 1 and sub["last_error"] is None
    for w in works:
        row = await env.work(w.aweme_id)
        assert row["status"] == "completed" and row["has_cover"] == 1
        f = await env.db.fetchone("SELECT * FROM work_files WHERE work_id=?", (row["id"],))
        path = env.ctx.config.download_dir / f["rel_path"]
        assert sha(path.read_bytes()) == sha(files.specs[f"a{int(w.aweme_id[1:])}.mp4"].data)
        assert f["rel_path"].startswith("博主一_1001/") and f["rel_path"].endswith(f"_{w.aweme_id}.mp4")
    r = await env.client.get(f"{API}/subscriptions/{sid}")
    assert r.json()["state"] == "synced" and r.json()["counts"]["completed"] == 7

    # 第二次（增量）：新增 2 个，只翻第一页
    new = make_videos(files, "a", [100, 101])
    env.engine.users[s].works[:0] = new
    for w in new:
        w.author_sec_user_id = s
    env.engine.page_calls.clear()
    hits_before = {n: files.specs[f"a{n}.mp4"].hits for n in range(1, 8)}
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_found"] == 2 and run["works_completed"] == 2
    assert env.engine.page_calls == [(s, 0), (s, 1)]  # 第 2 页全部已在库中就停止
    assert {n: files.specs[f"a{n}.mp4"].hits for n in range(1, 8)} == hits_before

    r = await env.client.get(f"{API}/works", params={"subscription_id": sid, "page_size": 100})
    assert r.json()["total"] == 9
    assert set(r.json()["items"][0]) == WORK_KEYS
    assert r.json()["items"][0]["cover_url"].startswith("/api/v1/works/")


async def test_pinned_old_work_does_not_hide_new(make_env, files):
    """A5：置顶的旧作品不参与“整页已在库中”的判断。"""
    env = await make_env()
    s = sec(1)
    old = make_videos(files, "p", list(range(10, 16)))
    env.engine.add_user(s, "博主", "1", old)
    await env.add_subs(s)
    assert (await env.run_and_wait())["works_completed"] == 6

    # 现在：旧作品 15 被置顶放在第一位，后面是 1 个新作品，再后面是已下载的旧作品
    pinned = old[-1]
    pinned.is_top = True
    new = make_videos(files, "p", [200])
    env.engine.users[s].works = [pinned, *new, *old[:-1]]
    for w in new:
        w.author_sec_user_id = s
    run = await env.run_and_wait()
    assert run["works_completed"] == 1
    assert (await env.work(aid(200)))["status"] == "completed"

    # 第一页只有置顶旧作品 + 旧作品时停止，不会继续翻
    env.engine.page_calls.clear()
    run = await env.run_and_wait()
    assert run["works_found"] == 0 and env.engine.page_calls == [(s, 0)]


async def _wait_completed(env, aweme_ids, timeout=20):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        rows = [await env.work(a) for a in aweme_ids]
        if all(r is not None and r["status"] == "completed" for r in rows):
            return
        await asyncio.sleep(0.02)
    raise AssertionError("作品没有按时完成")


async def test_interrupted_after_first_page_finds_later_new_works(make_env, files):
    """A5：历史已下完后，某次任务处理完第 1 页新作品就被取消，下次能补齐后面页的新作品（01 §5.2 第 4 步）。"""
    env = await make_env()
    await env.set_settings(concurrency=1)
    s = sec(1)
    old = make_videos(files, "o", list(range(10, 16)))  # 发布于 10–15 天前
    env.engine.add_user(s, "博主", "1", old)
    [sid] = await env.add_subs(s)
    assert (await env.run_and_wait())["works_completed"] == 6
    sub = await env.db.fetchone("SELECT * FROM subscriptions WHERE id=?", (sid,))
    assert sub["backfill_done"] == 1 and sub["synced_until"] == to_db(old[0].published_at)

    # 新发布 6 个（两页）。第 2 页的第一个作品很慢，处理完第 1 页后取消任务
    new = []
    for n in range(1, 7):
        data = blob(1_000_000 if n == 4 else 20_000, 300 + n)
        files.add(f"n{n}.mp4", data, delay=0.03 if n == 4 else 0, chunk=32 * 1024)
        w = video(aid(300 + n), files.url(f"n{n}.mp4"), title=f"新作品{n}")
        w.published_at = old[0].published_at + timedelta(hours=10 - n)
        w.author_sec_user_id = s
        new.append(w)
    env.engine.users[s].works[:0] = new
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    await _wait_completed(env, [aid(301), aid(302), aid(303)])
    assert (await env.client.post(f"{API}/runs/{run_id}/cancel")).status_code == 202
    assert (await env.wait_run(run_id))["status"] == "cancelled"
    sub = await env.db.fetchone("SELECT * FROM subscriptions WHERE id=?", (sid,))
    assert sub["synced_until"] == to_db(old[0].published_at)  # 取消时不更新

    files.specs["n4.mp4"].delay = 0
    env.engine.page_calls.clear()
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    for n in range(1, 7):
        assert (await env.work(aid(300 + n)))["status"] == "completed", n
    # 第 1 页全部已知但比 synced_until 新，继续；第 3 页全部已知且不晚于 synced_until，停止
    assert env.engine.page_calls == [(s, 0), (s, 1), (s, 2)]
    sub = await env.db.fetchone("SELECT * FROM subscriptions WHERE id=?", (sid,))
    assert sub["synced_until"] == to_db(new[0].published_at)

    # 再跑一次：第 1 页全部已知且不晚于 synced_until，只翻 1 页
    env.engine.page_calls.clear()
    run = await env.run_and_wait()
    assert run["works_found"] == 0 and env.engine.page_calls == [(s, 0)]


async def test_page_error_after_first_page_keeps_synced_until(make_env, files):
    """A5：列表在第 2 页出错时 synced_until 不变，下次继续翻到后面的新作品。"""
    env = await make_env()
    s = sec(1)
    old = make_videos(files, "q", list(range(10, 13)))
    env.engine.add_user(s, "博主", "1", old)
    [sid] = await env.add_subs(s)
    await env.run_and_wait()
    before = await env.db.scalar("SELECT synced_until FROM subscriptions WHERE id=?", (sid,))
    new = make_videos(files, "q", list(range(1, 7)))  # 1–6 天前，比旧作品新
    for w in new:
        w.author_sec_user_id = s
    env.engine.users[s].works[:0] = new
    env.engine.page_errors[s] = {1: RequestFailed("列表请求重试耗尽")}
    run = await env.run_and_wait()
    assert run["status"] == "partial" and run["works_completed"] == 3
    assert await env.db.scalar("SELECT synced_until FROM subscriptions WHERE id=?", (sid,)) == before

    env.engine.page_errors.clear()
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_completed"] == 3
    assert all([(await env.work(aid(n)))["status"] == "completed" for n in range(1, 7)])


async def test_page_of_only_pinned_does_not_stop(make_env, files):
    """A5：整页都是置顶作品时不停止翻页。"""
    env = await make_env()
    s = sec(1)
    old = make_videos(files, "t", list(range(10, 16)))
    env.engine.add_user(s, "博主", "1", old)
    await env.add_subs(s)
    await env.run_and_wait()
    pinned = old[3:6]  # 3 个最旧的作品被置顶，正好占满第 1 页
    for w in pinned:
        w.is_top = True
    new = make_videos(files, "t", [1])
    new[0].author_sec_user_id = s
    env.engine.users[s].works = [*pinned, *new, *old[:3]]
    env.engine.page_size = 3
    run = await env.run_and_wait()
    assert run["works_completed"] == 1 and (await env.work(aid(1)))["status"] == "completed"


async def test_retry_exactly_three_times_then_failed(make_env, files):
    """A6：首次失败后恰好重试 3 次（等待 5/15/45 秒）然后失败；之后定时任务不再自动尝试；手动重试有效。"""
    env = await make_env()
    s = sec(1)
    spec = files.add("bad.mp4", blob(5000, 9), fail_always=503)
    env.engine.add_user(s, "博主", "1", [video(aid(1), files.url("bad.mp4"))])
    await env.add_subs(s)
    run = await env.run_and_wait()
    assert run["status"] == "partial" and run["works_failed"] == 1
    assert spec.hits == 4
    assert env.clock.sleeps == [5, 15, 45]
    w = await env.work(aid(1))
    assert w["status"] == "failed" and "HTTP 503" in w["error"]

    # 再次全量任务（等同定时任务的处理逻辑）不会再尝试
    run = await env.run_and_wait()
    assert spec.hits == 4 and run["works_found"] == 0
    # 定时任务
    env.ctx.scheduler  # noqa: B018
    run_id, _ = await env.ctx.worker.create_full_run("schedule")
    await env.wait_run(run_id)
    assert spec.hits == 4

    # 手动重试
    spec.fail_always = None
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"], 99999]})
    body = r.json()
    assert r.status_code == 200 and body["succeeded"] == [w["id"]]
    assert body["failed"] == [{"id": 99999, "message": "作品不存在"}]
    assert body["run"]["trigger"] == "retry" and body["run"]["subscriptions_total"] == 0
    run = await env.wait_run(body["run"]["id"])
    assert run["status"] == "completed" and run["items"][0]["work_id"] == w["id"]
    assert (await env.work(aid(1)))["status"] == "completed"
    # 重复提交 pending/completed
    r = await env.client.post(f"{API}/works/retry", json={"ids": []})
    assert r.json() == {"succeeded": [], "failed": [], "run": None}


async def test_gallery_partial_failure_and_fill_missing(make_env, files):
    """A7：图集有一张失败时整体不是 completed；重试只补缺失的文件。"""
    env = await make_env()
    s = sec(1)
    imgs = []
    for i in range(3):
        data = b"\xff\xd8\xff" + blob(3000, 50 + i)
        files.add(f"g{i}.jpeg", data, content_type="image/jpeg")
        imgs.append(files.url(f"g{i}.jpeg"))
    files.specs["g1.jpeg"].fail_always = 500
    env.engine.add_user(s, "图集博主", "2", [gallery(aid(1), imgs, title="三张图")])
    await env.add_subs(s)
    run = await env.run_and_wait()
    w = await env.work(aid(1))
    assert w["status"] == "failed" and "1/3" in w["error"]
    rows = await env.db.fetchall("SELECT idx, rel_path FROM work_files WHERE work_id=? ORDER BY idx", (w["id"],))
    assert [r["idx"] for r in rows] == [0, 2]
    assert rows[0]["rel_path"].endswith(f"_{aid(1)}_01.jpeg") and rows[1]["rel_path"].endswith("_03.jpeg")
    assert run["works_failed"] == 1
    detail = (await env.client.get(f"{API}/works/{w['id']}")).json()
    assert [f["index"] for f in detail["files"]] == [0, 2] and all(f["exists"] for f in detail["files"])
    assert detail["file_count"] == 3 and detail["cover_url"]

    hits = {i: files.specs[f"g{i}.jpeg"].hits for i in range(3)}
    files.specs["g1.jpeg"].fail_always = None
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    await env.wait_run(r.json()["run"]["id"])
    w = await env.work(aid(1))
    assert w["status"] == "completed"
    assert files.specs["g0.jpeg"].hits == hits[0] and files.specs["g2.jpeg"].hits == hits[2]
    assert files.specs["g1.jpeg"].hits == hits[1] + 1
    assert await env.db.scalar("SELECT COUNT(*) FROM work_files WHERE work_id=?", (w["id"],)) == 3


async def test_live_photo_files_flattened(make_env, files):
    env = await make_env()
    s = sec(1)
    files.add("l0.jpeg", b"\xff\xd8\xff" + b"0" * 100, content_type="image/jpeg")
    files.add("l1.mp4", blob(4000, 3), content_type="video/mp4")
    env.engine.add_user(s, "实况", "3", [gallery(aid(1), [files.url("l0.jpeg"), files.url("l1.mp4")],
                                                  live=[False, True])])
    await env.add_subs(s)
    await env.run_and_wait()
    w = await env.work(aid(1))
    assert w["type"] == "live_photo" and w["status"] == "completed"
    detail = (await env.client.get(f"{API}/works/{w['id']}")).json()
    assert [(f["index"], f["mime"]) for f in detail["files"]] == [(0, "image/jpeg"), (1, "video/mp4")]
    assert detail["files"][1]["name"].endswith("_02.mp4")


async def test_403_refreshes_url(make_env, files):
    """A9：地址返回 403 时用 get_work 刷新地址后成功。"""
    env = await make_env()
    s = sec(1)
    data = blob(30_000, 77)
    spec = files.add("tok.mp4", data, tokens={"fresh"})
    w = video(aid(1), files.url("tok.mp4", "expired"))
    env.engine.add_user(s, "博主", "1", [w])

    def refresh(rw):
        rw.files[0].url = files.url("tok.mp4", "fresh")
        return rw

    env.engine.refresh = refresh
    await env.add_subs(s)
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    assert env.engine.detail_calls == [aid(1)]
    assert spec.hits == 2 and env.clock.sleeps == [5]
    row = await env.work(aid(1))
    f = await env.db.fetchone("SELECT rel_path FROM work_files WHERE work_id=?", (row["id"],))
    assert sha((env.ctx.config.download_dir / f["rel_path"]).read_bytes()) == sha(data)


async def test_404_work_gone_marks_failed(make_env, files):
    env = await make_env()
    s = sec(1)
    files.add("gone.mp4", b"", fail_always=404)
    env.engine.add_user(s, "博主", "1", [video(aid(1), files.url("gone.mp4"))])
    env.engine.gone.add(aid(1))
    await env.add_subs(s)
    await env.run_and_wait()
    w = await env.work(aid(1))
    assert w["status"] == "failed" and w["error"] == "作品已不存在"


async def test_html_response_treated_as_failure(make_env, files):
    env = await make_env()
    s = sec(1)
    files.add("page.mp4", b"<html>login</html>", content_type="text/html; charset=utf-8")
    env.engine.add_user(s, "博主", "1", [video(aid(1), files.url("page.mp4"))])
    await env.add_subs(s)
    await env.run_and_wait()
    w = await env.work(aid(1))
    assert w["status"] == "failed" and "text/html" in w["error"]
    assert await env.db.scalar("SELECT COUNT(*) FROM work_files") == 0


async def test_pending_leftover_uses_get_work(make_env, files):
    """遗留的 pending 作品若不在扫描结果中，用 get_work 取地址。"""
    env = await make_env()
    s = sec(1)
    ws = make_videos(files, "l", [1, 2, 3, 4])
    env.engine.add_user(s, "博主", "1", ws)
    await env.add_subs(s)
    await env.run_and_wait()
    # 让 aid(4) 变成 pending（模拟上次中断），并让列表只返回最新一页
    await env.db.execute("UPDATE works SET status='pending' WHERE aweme_id=?", (aid(4),))
    env.engine.detail_calls.clear()
    run = await env.run_and_wait()
    assert env.engine.detail_calls == [aid(4)]
    assert (await env.work(aid(4)))["status"] == "completed" and run["works_completed"] == 1


async def test_concurrency_limit(make_env, files):
    env = await make_env()
    await env.set_settings(concurrency=2)
    s = sec(1)
    for i in range(5):
        files.add(f"c{i}.mp4", blob(200_000, i), delay=0.02, chunk=16384)
    env.engine.add_user(s, "博主", "1", [video(aid(i), files.url(f"c{i}.mp4")) for i in range(5)])
    env.engine.page_size = 5
    await env.add_subs(s)
    r = await env.client.post(f"{API}/runs")
    run_id = r.json()["id"]
    peak = 0
    speeds = []
    while True:
        d = (await env.client.get(f"{API}/runs/{run_id}")).json()
        peak = max(peak, len(d["active_files"]))
        speeds.append(d["speed_bps"])
        for a in d["active_files"]:
            assert set(a) == {"work_id", "title", "file_index", "file_count", "downloaded", "total", "attempt"}
            assert a["attempt"] == 1 and a["file_index"] == 0
        if d["status"] not in ("queued", "running"):
            break
        await asyncio.sleep(0.01)
    assert 1 <= peak <= 2
    assert d["bytes_downloaded"] == 5 * 200_000
