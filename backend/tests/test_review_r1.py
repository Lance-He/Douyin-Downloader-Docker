"""审查第 1 轮的 4 项必改 + 原画汇总 warning。每项先在旧代码上失败，再修改。"""

from __future__ import annotations

import asyncio

import pytest

from app.engine import NotLoggedIn
from tests.conftest import blob, sec, sha
from tests.fake_engine import video
from tests.mp4gen import make_mp4

API = "/api/v1"
A = "sessionid_ss=cookieAAAAsecret1"
B = "sessionid_ss=cookieBBBBsecret2"
S1 = "MS4wLjABAAAAreviewUser00000000000000000001"
KEEP_MSG = "原画暂时获取不到，已保留现有的原画文件"


def aid(n: int) -> str:
    return f"75{n:017d}"


async def _cookies(env, *pairs: tuple[str, str]) -> list[int]:
    ids = []
    for name, value in pairs:
        r = await env.client.post(f"{API}/cookies", json={"name": name, "cookie": value})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


async def _status(env) -> dict[str, dict]:
    return {c["name"]: c for c in (await env.client.get(f"{API}/cookies")).json()["items"]}


async def _logs(env, run_id: int) -> list[tuple[str, str]]:
    return [(r["level"], r["message"]) for r in await env.db.fetchall(
        "SELECT level, message FROM run_logs WHERE run_id=? ORDER BY id", (run_id,))]


# 1. 重新下载不能让原画倒退为列表档 ----------------------------------------
async def _original_downloaded(env, files):
    """先正常下载一次，得到 source=original 的作品。返回 (work_id, 原画内容, 列表内容)。"""
    env.engine.original_base = files.base
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=300_000, seed=2, moov_at_end=False)
    files.add("list.mp4", lst)
    files.add("orig-u1", orig)
    env.engine.add_user(S1, "原画博主", "7001", [
        video(aid(1), files.url("list.mp4"), uri="u1", width=720, height=1280, size=len(lst), codec="h264")])
    await env.add_subs(S1)
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    w = await env.work(aid(1))
    d = (await env.client.get(f"{API}/works/{w['id']}")).json()
    assert d["files"][0]["source"] == "original"
    return w["id"], orig, lst


async def _redownload(env, wid: int) -> dict:
    r = await env.client.post(f"{API}/works/retry", json={"ids": [wid]})
    return await env.wait_run(r.json()["run"]["id"])


async def _content(env, wid: int) -> tuple[dict, bytes]:
    d = (await env.client.get(f"{API}/works/{wid}")).json()
    r = await env.client.get(f"{API}/works/{wid}/files/0")
    return d, r.content


@pytest.mark.parametrize("how", ["probe_fails", "download_fails"])
async def test_redownload_keeps_original_when_only_list_available(make_env, files, how):
    env = await make_env()
    wid, orig, _lst = await _original_downloaded(env, files)
    spec = files.specs["orig-u1"]
    hits_list = files.specs["list.mp4"].hits
    if how == "probe_fails":
        spec.fail_always = 403
    else:
        spec.statuses = [200, 503, 503, 503, 503]  # 探测成功（moov 在开头，一次请求），下载 4 次都失败
    run = await _redownload(env, wid)
    assert run["status"] == "partial" and run["works_failed"] == 1 and run["works_completed"] == 0
    d, content = await _content(env, wid)
    assert d["status"] == "completed" and d["error"] == KEEP_MSG
    assert d["files"][0]["source"] == "original" and sha(content) == sha(orig)
    assert files.specs["list.mp4"].hits == hits_list  # 判断在下载列表档之前，没有白下
    assert [i["status"] for i in run["items"]] == ["failed"]


async def test_redownload_original_off_replaces_with_list(make_env, files):
    """原画开关关闭时重新下载属于有意为之，照常替换。"""
    env = await make_env()
    wid, _orig, lst = await _original_downloaded(env, files)
    await env.set_settings(original_quality=False)
    run = await _redownload(env, wid)
    assert run["status"] == "completed"
    d, content = await _content(env, wid)
    assert d["files"][0]["source"] == "list" and sha(content) == sha(lst) and d["error"] is None


async def test_redownload_list_better_replaces(make_env, files):
    """choose_source 判断列表更好时照常替换。"""
    env = await make_env()
    wid, _orig, _lst = await _original_downloaded(env, files)
    better = make_mp4(1080, 1920, "h264", mdat=50_000, seed=3)
    files.specs["list.mp4"].data = better
    env.engine.users[S1].works[0].files[0].width = 1080
    env.engine.users[S1].works[0].files[0].height = 1920
    env.engine.users[S1].works[0].files[0].size = len(better)
    run = await _redownload(env, wid)
    assert run["status"] == "completed"
    d, content = await _content(env, wid)
    assert d["files"][0]["source"] == "list" and sha(content) == sha(better)
    assert (d["files"][0]["width"], d["files"][0]["height"]) == (1080, 1920)


async def test_redownload_original_missing_on_disk_replaces(make_env, files):
    """现有原画文件已不在磁盘上：不算“有原画可保留”，用列表档补上。"""
    env = await make_env()
    wid, _orig, lst = await _original_downloaded(env, files)
    rel = (await env.db.fetchone("SELECT rel_path FROM work_files WHERE work_id=?", (wid,)))["rel_path"]
    (env.ctx.config.download_dir / rel).unlink()
    files.specs["orig-u1"].fail_always = 403
    run = await _redownload(env, wid)
    assert run["status"] == "completed"
    d, content = await _content(env, wid)
    assert d["files"][0]["source"] == "list" and sha(content) == sha(lst)


# 原画汇总 warning --------------------------------------------------------
async def test_summary_warning_for_list_fallbacks(make_env, files):
    env = await make_env()
    env.engine.original_base = files.base
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    files.add("list.mp4", lst)
    files.add("orig-u1", b"x", fail_always=403)  # 探测失败
    files.add("orig-u2", make_mp4(720, 1280, "h264", mdat=300_000, seed=2, moov_at_end=False),
              statuses=[200, 503, 503, 503, 503])  # 探测成功，下载失败后退回列表
    files.add("orig-u3", make_mp4(720, 1280, "h264", mdat=300_000, seed=3, moov_at_end=False))  # 正常用原画
    env.engine.add_user(S1, "原画博主", "7001", [
        video(aid(i), files.url("list.mp4"), days_ago=i, uri=f"u{i}", width=720, height=1280, size=len(lst))
        for i in (1, 2, 3)])
    await env.add_subs(S1)
    await env.set_settings(concurrency=1)
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_completed"] == 3
    warns = [m for lv, m in await _logs(env, run["id"]) if lv == "warning"]
    assert "2 个作品未能获取原画，已下载清晰度列表最高档，可在作品页重新下载" in warns
    # 没有退回列表的任务不写这条
    run2 = await env.run_and_wait()
    assert not any("未能获取原画" in m for _lv, m in await _logs(env, run2["id"]))


# 2. 成功过的 Cookie 连续返回空内容：按临时限制处理 -----------------------
def _users(env, files, n: int) -> list[str]:
    files.add("v.mp4", blob(3000, 7))
    secs = []
    for i in range(1, n + 1):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(aid(100 + i), files.url("v.mp4"))])
        secs.append(sec(i))
    return secs


async def test_empty_body_after_success_cools_and_switches(make_env, files):
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    secs = _users(env, files, 3)
    env.engine.empty_rules = {("cookieAAAA", secs[1]), ("cookieAAAA", secs[2])}
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "completed", run
    assert (run["subscriptions_done"], run["works_found"], run["works_completed"], run["works_failed"]) == (3, 3, 3, 0)
    st = await _status(env)
    assert st["甲"]["status"] == "valid" and st["甲"]["cooldown_until"] is not None  # 不标失效
    assert st["乙"]["active"] is True
    prof = [(s, c) for k, s, c in env.engine.calls if k == "profile"]
    assert prof == [(secs[0], A), (secs[1], A), (secs[2], A), (secs[1], B), (secs[2], B)]
    msgs = [m for _lv, m in await _logs(env, run["id"])]
    assert any("Cookie「甲」" in m and "空内容" in m and "冷却 60 分钟" in m for m in msgs)
    assert (await env.client.get(f"{API}/dashboard")).json()["schedule"]["paused_reason"] is None


async def test_empty_body_after_success_single_cookie_network_error(make_env, files):
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A))
    secs = _users(env, files, 4)
    env.engine.empty_rules = {("cookieAAAA", secs[1]), ("cookieAAAA", secs[2])}
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "network_error", run
    assert "抖音连续返回空内容，可能被临时限制，已停止，稍后会按计划再试" in run["message"]
    assert [i["status"] for i in run["items"]] == ["completed", "failed", "skipped", "skipped"]  # 触发停止的项为 skipped，同 1.0.0
    st = (await _status(env))["甲"]
    assert st["status"] == "valid" and st["cooldown_until"] is not None
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"]["paused_reason"] is None and d["cookie"]["status"] == "valid"


async def test_empty_body_never_succeeded_still_invalid(make_env, files):
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A))
    secs = _users(env, files, 3)
    env.engine.empty_rules = {("cookieAAAA", s) for s in secs}
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert (await _status(env))["甲"]["status"] == "invalid"


async def test_empty_body_mixed_with_explicit_rejection_is_invalid(make_env, files):
    """阈值内的几次不全是空内容（有明确的未登录）：仍按失效处理。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A))
    secs = _users(env, files, 3)
    env.engine.empty_rules = {("cookieAAAA", secs[1])}
    env.engine.profile_errors[secs[2]] = NotLoggedIn("用户未登录")
    await env.add_subs(*secs)
    run = await env.run_and_wait()
    assert run["reason"] == "cookie_invalid"
    assert (await _status(env))["甲"]["status"] == "invalid"


async def test_empty_body_retry_run_after_success(make_env, files):
    """重试任务：详情接口先成功、后连续空内容 → 冷却并切换，作品都完成。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    files.add("v.mp4", blob(3000, 7), fail_always=503)
    env.engine.add_user(S1, "博主", "1", [video(aid(i), files.url("v.mp4"), days_ago=i) for i in (1, 2, 3)])
    await env.add_subs(S1)
    await env.run_and_wait()
    files.specs["v.mp4"].fail_always = None
    env.engine.empty_rules = {("cookieAAAA", aid(2)), ("cookieAAAA", aid(3))}
    ids = [w["id"] for w in await env.db.fetchall("SELECT id FROM works ORDER BY published_at DESC")]
    r = await env.client.post(f"{API}/works/retry", json={"ids": ids})
    run = await env.wait_run(r.json()["run"]["id"])
    assert run["status"] == "completed", run
    assert (run["works_completed"], run["works_failed"]) == (3, 0)
    assert [(i["status"], i["failed"]) for i in run["items"]] == [("completed", 0)] * 3
    assert (await _status(env))["甲"]["status"] == "valid"


# 3. 第 2 页才被明确拒绝 --------------------------------------------------
async def test_rejected_on_page_2_for_consecutive_subs_switches(make_env, files):
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A), ("乙", B))
    env.engine.invalid_cookies = {"cookieAAAA"}
    env.engine.invalid_from_page = 1
    files.add("v.mp4", blob(3000, 7))
    for i in (1, 2, 3):
        env.engine.add_user(sec(i), f"博主{i}", str(i),
                            [video(aid(i * 10 + j), files.url("v.mp4"), days_ago=j) for j in range(4)])
    env.engine.page_size = 2
    await env.add_subs(sec(1), sec(2), sec(3))
    run = await env.run_and_wait()
    assert run["status"] == "completed", run
    assert (run["subscriptions_done"], run["works_found"], run["works_completed"], run["works_failed"]) == \
        (3, 12, 12, 0)
    assert files.specs["v.mp4"].hits == 12  # 第 1 页已下载的不重复下载
    assert [(i["status"], i["completed"], i["failed"]) for i in run["items"]] == [("completed", 4, 0)] * 3
    st = await _status(env)
    assert st["甲"]["status"] == "invalid" and st["乙"]["status"] == "valid"
    pages = [(s, c) for k, s, c in env.engine.calls if k == "pages"]
    assert pages == [(sec(1), A), (sec(2), A), (sec(1), B), (sec(2), B), (sec(3), B)]


async def test_no_valid_flapping_after_rejection(make_env, files, monkeypatch):
    """同一任务内出现过明确拒绝后，不再写回 valid，直到有博主完整处理成功。"""
    env = await make_env(cookie=None)
    ids = await _cookies(env, ("甲", A))
    await env.db.execute("UPDATE cookies SET status='invalid' WHERE id=?", (ids[0],))
    files.add("v.mp4", blob(3000, 7))
    for i in (1, 2, 3):
        env.engine.add_user(sec(i), f"博主{i}", str(i),
                            [video(aid(i * 10 + j), files.url("v.mp4"), days_ago=j) for j in range(4)])
    env.engine.page_size = 2
    env.engine.profile_errors[sec(1)] = NotLoggedIn("用户未登录")
    env.engine.page_errors[sec(2)] = {1: NotLoggedIn("作品列表接口缺少作品字段")}
    await env.add_subs(sec(1), sec(2), sec(3))
    written: list[str] = []
    real = env.ctx.cookies.set_status

    async def spy(cid, status, *a, **k):  # noqa: ANN001, ANN002, ANN003, ANN202
        written.append(status)
        return await real(cid, status, *a, **k)

    monkeypatch.setattr(env.ctx.cookies, "set_status", spy)
    run = await env.run_and_wait()
    assert run["status"] == "failed" and run["reason"] == "cookie_invalid"
    assert "valid" not in written and written[-1] == "invalid"
    assert [i["status"] for i in run["items"]] == ["failed", "skipped", "skipped"]


async def test_valid_written_after_sub_completes(make_env, files, monkeypatch):
    """拒绝之后有博主完整处理成功：清零，并写回 valid。"""
    env = await make_env(cookie=None)
    ids = await _cookies(env, ("甲", A))
    await env.db.execute("UPDATE cookies SET status='invalid' WHERE id=?", (ids[0],))
    files.add("v.mp4", blob(3000, 7))
    for i in (1, 2, 3, 4):
        env.engine.add_user(sec(i), f"博主{i}", str(i), [video(aid(i * 10), files.url("v.mp4"))])
    env.engine.profile_errors[sec(1)] = NotLoggedIn("用户未登录")
    env.engine.profile_errors[sec(3)] = NotLoggedIn("用户未登录")
    await env.add_subs(sec(1), sec(2), sec(3), sec(4))
    run = await env.run_and_wait()
    assert run["status"] == "partial" and run["reason"] is None  # 1 与 3 之间有 2 完整成功，不连续
    assert [i["status"] for i in run["items"]] == ["failed", "completed", "failed", "completed"]
    assert (await _status(env))["甲"]["status"] == "valid"


# 4. 短链接：超时只算自己实际解析的时间，整体有上限 -----------------------
async def test_short_links_queue_time_not_counted(make_env, monkeypatch):
    env = await make_env()
    monkeypatch.setattr("app.api.subscriptions.RESOLVE_TIMEOUT", 0.5)
    env.engine.resolve_delay = 0.2  # 3 个并发，12 个共约 0.8 秒；排在后面的排队时间超过 0.5 秒
    for i in range(12):
        env.engine.short_links[f"q{i}"] = sec(200 + i)
    text = "\n".join(f"https://v.douyin.com/q{i}/" for i in range(12))
    pv = (await env.client.post(f"{API}/subscriptions/import/preview", json={"text": text})).json()
    assert pv["counts"]["new"] == 12, pv["counts"]
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": text})
    assert r.json()["added"] == 12, r.json()


async def test_short_links_total_cap(make_env, monkeypatch):
    env = await make_env()
    monkeypatch.setattr("app.api.subscriptions.RESOLVE_TIMEOUT", 5, raising=False)
    monkeypatch.setattr("app.api.subscriptions.RESOLVE_TOTAL", 0.5, raising=False)
    env.engine.resolve_delay = 0.3
    for i in range(9):
        env.engine.short_links[f"t{i}"] = sec(300 + i)
    text = "\n".join(f"https://v.douyin.com/t{i}/" for i in range(9))
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    pv = (await env.client.post(f"{API}/subscriptions/import/preview", json={"text": text})).json()
    assert loop.time() - t0 < 2
    assert pv["counts"]["new"] == 3 and pv["counts"]["error"] == 6, pv["counts"]
    assert all("可重试" in i["message"] for i in pv["items"] if i["status"] == "error")
    r = (await env.client.post(f"{API}/subscriptions/batch", json={"text": text})).json()
    assert r["added"] == 3  # 预览不写库，这里在总上限内解析完的 3 个被添加
    errs = [x for x in r["results"] if x["status"] == "error"]
    assert len(errs) == 6 and all("可重试" in x["message"] for x in errs)


async def test_retry_run_detail_success_resets_streak(make_env, files):
    """重试任务：一个作品成功取到详情就清零。第 1、3 个失败、中间第 2 个成功：不连续，不触发任何保护。"""
    env = await make_env(cookie=None)
    await _cookies(env, ("甲", A))
    files.add("v.mp4", blob(3000, 7), fail_always=503)
    env.engine.add_user(S1, "博主", "1", [video(aid(i), files.url("v.mp4"), days_ago=i) for i in (1, 2, 3)])
    await env.add_subs(S1)
    await env.run_and_wait()
    files.specs["v.mp4"].fail_always = None
    env.engine.empty_rules = {("cookieAAAA", aid(1)), ("cookieAAAA", aid(3))}
    ids = [w["id"] for w in await env.db.fetchall("SELECT id FROM works ORDER BY published_at DESC")]
    r = await env.client.post(f"{API}/works/retry", json={"ids": ids})
    run = await env.wait_run(r.json()["run"]["id"])
    assert run["status"] == "partial" and run["reason"] is None, run
    assert [i["status"] for i in run["items"]] == ["failed", "completed", "failed"]
    assert (await _status(env))["甲"]["status"] == "valid"
