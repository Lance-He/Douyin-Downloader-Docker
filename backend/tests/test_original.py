"""F8–F10：原画。选择规则（纯函数）、探测（开头 64 KB / 末尾、跳转、首次 403 或超时后成功、不带 Cookie）、
下载与退回列表、已完成作品不再请求、续传不把原画与列表拼接、ETag 变化。"""

from __future__ import annotations

import asyncio

import pytest

from app.original import VideoSpec, choose_source
from tests.conftest import sha
from tests.fake_engine import video
from tests.mp4gen import make_mp4

API = "/api/v1"
S1 = "MS4wLjABAAAAoriginalUser000000000000001"


def aid(n: int) -> str:
    return f"73{n:017d}"


# 选择规则 ----------------------------------------------------------------
def V(w, h, size, codec="h264"):  # noqa: ANN001, ANN201, N802
    return VideoSpec(w, h, size, codec)


@pytest.mark.parametrize("lst,orig,expect", [
    (V(1080, 1920, 1000), None, "list"),                                  # 1. 请求失败
    (V(1080, 1920, 1000), V(1080, 1920, None), "list"),                   # 1. 大小未知
    (V(1080, 1920, 1000), V(1440, 2560, 900), "original"),                # 2. 长边更大
    (V(1080, 1920, 1000), V(720, 1280, 5000), "list"),                    # 2. 长边更小（更差）
    (V(1080, 1920, 1000), V(1920, 1080, 1001), "original"),               # 横竖不同但长边相同 → 比大小
    (V(1080, 1920, 1000), V(1080, 1920, 10_000), "original"),             # 3. 相同分辨率，原画大（实测中位 10 倍）
    (V(1080, 1920, 1000), V(1080, 1920, 1000), "list"),                   # 3. 完全相同
    (V(1080, 1920, 1000), V(1080, 1920, 999), "list"),                    # 3. 原画更小
    (V(1080, 1920, 1000, "h265"), V(1080, 1920, 1400, "h264"), "list"),   # 3. 列表 H.265、原画 H.264：要 1.5 倍
    (V(1080, 1920, 1000, "h265"), V(1080, 1920, 1500, "h264"), "original"),
    (V(1080, 1920, 1000, "h264"), V(1080, 1920, 1001, "h265"), "original"),  # 其余编码组合：更大就选
    (V(1080, 1920, 1000, "h265"), V(1080, 1920, 1001, "h265"), "original"),
    (V(1080, 1920, 1000), V(None, None, 1499), "list"),                   # 4. 宽高读不出：要 1.5 倍
    (V(1080, 1920, 1000), V(None, None, 1500), "original"),
    (V(None, None, 1000), V(1080, 1920, 1001), "original"),               # 列表宽高未知：比大小
    (V(1080, 1920, None), V(1080, 1920, 5000), "list"),                   # 列表大小未知：保持列表
])
def test_choose_source(lst, orig, expect):
    assert choose_source(lst, orig) == expect


# 集成 --------------------------------------------------------------------
async def _setup(env, files, *, orig: bytes | None, lst: bytes, list_size: int | None = -1, list_codec="h264",
                 list_dims=(720, 1280), n: int = 1, **orig_kw):
    env.engine.original_base = files.base
    files.add("list.mp4", lst)
    if orig is not None:
        files.add("orig-u1", orig, **orig_kw)
    works = [video(aid(i), files.url("list.mp4"), days_ago=i, uri=f"u{i}" if i == 1 else f"u{i}",
                   width=list_dims[0], height=list_dims[1], size=len(lst) if list_size == -1 else list_size,
                   codec=list_codec) for i in range(1, n + 1)]
    env.engine.add_user(S1, "原画博主", "7001", works)
    await env.add_subs(S1)


async def _file_info(env, aweme_id: str) -> tuple[dict, bytes]:
    w = await env.work(aweme_id)
    d = (await env.client.get(f"{API}/works/{w['id']}")).json()
    f = d["files"][0]
    r = await env.client.get(f"{API}/works/{w['id']}/files/0")
    return f, r.content


def _probe_ranges(spec) -> list[str]:  # noqa: ANN001
    return [r for r in spec.ranges_seen if r and not r.endswith("-")]


def _download_ranges(spec) -> list[str]:  # noqa: ANN001
    return [r for r in spec.ranges_seen if r and r.endswith("-")]


async def test_original_better_moov_at_end(make_env, files):
    """原画更大（moov 在末尾）：两次探测请求（开头 64 KB + 末尾），选原画；不带 Cookie、保留 Referer。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, moov_at_end=False, seed=1)
    orig = make_mp4(720, 1280, "h265", mdat=400_000, moov_at_end=True, seed=2)
    await _setup(env, files, orig=orig, lst=lst)
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_completed"] == 1
    f, content = await _file_info(env, aid(1))
    assert sha(content) == sha(orig)
    assert (f["source"], f["width"], f["height"], f["codec"]) == ("original", 720, 1280, "h265")
    spec = files.specs["orig-u1"]
    probes = _probe_ranges(spec)
    assert probes[0] == "bytes=0-65535" and len(probes) == 2
    tail_start = orig.index(b"moov") - 4
    assert probes[1] == f"bytes={tail_start}-{len(orig) - 1}"
    assert all("cookie" not in h for h in spec.headers_seen)
    assert all(h.get("referer") == "https://www.douyin.com/" for h in spec.headers_seen)
    assert files.specs["list.mp4"].hits == 0
    logs = [r["message"] for r in await env.db.fetchall("SELECT message FROM run_logs")]
    assert any("使用原画" in m and "720×1280" in m for m in logs)


async def test_original_moov_at_start_single_probe(make_env, files):
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(1080, 1920, "h264", mdat=30_000, moov_at_end=False, seed=2)  # 长边更大，文件更小也选原画
    await _setup(env, files, orig=orig, lst=lst)
    await env.run_and_wait()
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and (f["width"], f["height"]) == (1080, 1920) and sha(content) == sha(orig)
    assert _probe_ranges(files.specs["orig-u1"]) == ["bytes=0-65535"]


@pytest.mark.parametrize("case", ["worse", "same", "h265_list_needs_1_5x"])
async def test_original_not_chosen(make_env, files, case):
    env = await make_env()
    if case == "worse":
        lst = make_mp4(720, 1280, "h264", mdat=100_000, seed=1)
        orig = make_mp4(720, 1280, "h264", mdat=50_000, seed=2)
        codec = "h264"
    elif case == "same":
        lst = make_mp4(720, 1280, "h264", mdat=100_000, seed=1)
        orig = make_mp4(720, 1280, "h264", mdat=100_000, seed=2)
        codec = "h264"
    else:
        lst = make_mp4(720, 1280, "h265", mdat=100_000, seed=1)
        orig = make_mp4(720, 1280, "h264", mdat=140_000, seed=2)
        codec = "h265"
    await _setup(env, files, orig=orig, lst=lst, list_codec=codec)
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "list" and sha(content) == sha(lst)
    assert _download_ranges(files.specs["orig-u1"]) == []  # 只探测，没有下载原画


@pytest.mark.parametrize("ratio,expect", [(1.3, "list"), (1.6, "original")])
async def test_original_unparseable(make_env, files, ratio, expect):
    """原画宽高读不出：大小达到列表 1.5 倍才选。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=50_000, seed=1)
    orig = bytes(range(256)) * int(len(lst) * ratio / 256)  # 没有 moov
    await _setup(env, files, orig=orig, lst=lst, content_type="video/mp4")
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    f, content = await _file_info(env, aid(1))
    assert f["source"] == expect
    assert sha(content) == sha(orig if expect == "original" else lst)


async def test_original_probe_fails_uses_list(make_env, files):
    """请求失败（一直 403）：最多重试 2 次，用列表；只记 info，不算失败，不占下载重试次数。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=50_000, seed=1)
    await _setup(env, files, orig=b"x" * 100, lst=lst, fail_always=403)
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_failed"] == 0
    assert files.specs["orig-u1"].hits == 3
    assert env.clock.sleeps.count(1.0) == 2
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "list" and sha(content) == sha(lst)
    rows = await env.db.fetchall("SELECT level, message FROM run_logs WHERE message LIKE '%原画查询失败%'")
    assert [r["level"] for r in rows] == ["info"]
    assert files.specs["list.mp4"].hits == 1  # 列表下载一次成功，attempt 仍为 1


async def test_original_probe_first_403_then_ok(make_env, files):
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=200_000, seed=2)
    await _setup(env, files, orig=orig, lst=lst, statuses=[403])
    await env.run_and_wait()
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and sha(content) == sha(orig)
    assert _probe_ranges(files.specs["orig-u1"])[:2] == ["bytes=0-65535", "bytes=0-65535"]


async def test_original_probe_first_timeout_then_ok(make_env, files, monkeypatch):
    monkeypatch.setattr("app.original.REQUEST_TIMEOUT", 0.3)
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=200_000, seed=2)
    await _setup(env, files, orig=orig, lst=lst, hangs=[1.5])
    await env.run_and_wait()
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and sha(content) == sha(orig)


async def test_original_probe_total_timeout(make_env, files, monkeypatch):
    """每次都超时：整个探测不超过上限，之后用列表。"""
    monkeypatch.setattr("app.original.REQUEST_TIMEOUT", 0.2)
    monkeypatch.setattr("app.original.TOTAL_TIMEOUT", 0.5)
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    await _setup(env, files, orig=b"x" * 1000, lst=lst, hangs=[5, 5, 5])
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    run = await env.run_and_wait()
    assert loop.time() - t0 < 4
    assert run["status"] == "completed"
    f, _ = await _file_info(env, aid(1))
    assert f["source"] == "list"


async def test_original_redirect_to_cdn(make_env, files):
    """原画地址跳转到 CDN：探测和下载都跟随跳转。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=300_000, seed=2)
    files.add("cdn1", orig, etag='"cdn-1"')
    files.add("cdn2", orig, etag='"cdn-2"')
    await _setup(env, files, orig=b"", lst=lst, redirects=["cdn1", "cdn2"])
    await env.run_and_wait()
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and sha(content) == sha(orig)
    assert files.specs["orig-u1"].hits >= 2 and files.specs["cdn1"].hits + files.specs["cdn2"].hits >= 2


@pytest.mark.parametrize("same_etag", [True, False])
async def test_original_resume_across_cdns(make_env, files, same_etag):
    """F10：原画下载中途断开，重试时跳到另一个 CDN。ETag 相同则续传；不同则从头下，最终哈希都正确。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=600_000, seed=2)
    # moov 在末尾：探测两次（开头、末尾）都在 cdn1，第三次（下载）在 cdn1 断开，重试跳到 cdn2
    files.add("cdn1", orig, etag='"same"' if same_etag else '"cdn-1"', drops=[None, None, 200_000])
    files.add("cdn2", orig, etag='"same"' if same_etag else '"cdn-2"')
    await _setup(env, files, orig=b"", lst=lst, redirects=["cdn1", "cdn1", "cdn1", "cdn2"])
    run = await env.run_and_wait()
    assert run["status"] == "completed", run
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and sha(content) == sha(orig)
    ranges = _download_ranges(files.specs["cdn2"])
    assert ranges and ranges[0] != "bytes=0-"  # 第二次带着已下载的偏移请求
    starts = (_download_ranges(files.specs["cdn1"]) + ranges).count("bytes=0-")
    if same_etag:
        assert starts == 1  # 续传：只有第一次是从 0 开始
    else:
        assert starts == 2  # ETag 不同：清空后从头重下（每次跳转的 CDN 不同，重下可能落在任一个）


async def test_original_download_fails_falls_back_to_list(make_env, files):
    """原画下载重试仍失败：退回列表最高档完整下载一次，作品不失败。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=200_000, seed=2, moov_at_end=False)  # 探测只请求一次
    await _setup(env, files, orig=orig, lst=lst, statuses=[200, 503, 503, 503, 503])
    run = await env.run_and_wait()
    assert run["status"] == "completed" and run["works_failed"] == 0 and run["works_completed"] == 1
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "list" and sha(content) == sha(lst)
    assert files.specs["orig-u1"].hits == 5
    logs = [r["message"] for r in await env.db.fetchall("SELECT message FROM run_logs")]
    assert any("原画下载失败" in m and "改用清晰度列表" in m for m in logs)


async def test_original_off(make_env, files):
    env = await make_env()
    await env.set_settings(original_quality=False)
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(1080, 1920, "h264", mdat=400_000, seed=2)
    await _setup(env, files, orig=orig, lst=lst)
    await env.run_and_wait()
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "list" and sha(content) == sha(lst)
    assert files.specs["orig-u1"].hits == 0


async def test_no_original_requests_for_completed(make_env, files):
    """F9：每次检查更新时，已完成的作品不发原画请求；新作品才查。"""
    env = await make_env()
    lst = make_mp4(720, 1280, "h264", mdat=20_000, seed=1)
    env.engine.original_base = files.base
    files.add("list.mp4", lst)
    origs = {}
    works = []
    for i in range(1, 4):
        origs[i] = files.add(f"orig-u{i}", make_mp4(720, 1280, "h264", mdat=60_000, seed=10 + i))
        works.append(video(aid(i), files.url("list.mp4"), days_ago=i, uri=f"u{i}", width=720, height=1280,
                           size=len(lst), codec="h264"))
    user = env.engine.add_user(S1, "原画博主", "7001", works)
    await env.add_subs(S1)
    await env.run_and_wait()
    hits = {i: s.hits for i, s in origs.items()}
    assert all(h >= 2 for h in hits.values())  # 探测 + 下载
    for _ in range(2):
        run = await env.run_and_wait()
        assert run["works_found"] == 0
    assert {i: s.hits for i, s in origs.items()} == hits
    # 新作品：只对它查询
    origs[4] = files.add("orig-u4", make_mp4(720, 1280, "h264", mdat=60_000, seed=14))
    new = video(aid(4), files.url("list.mp4"), uri="u4", width=720, height=1280, size=len(lst), codec="h264")
    new.published_at = works[0].published_at.replace(year=2027)
    new.author_sec_user_id = S1
    user.works.insert(0, new)
    run = await env.run_and_wait()
    assert run["works_found"] == 1
    assert {i: origs[i].hits for i in (1, 2, 3)} == hits and origs[4].hits >= 2
    # 重新下载（completed → 重试）：按新规则重新查询
    w = await env.work(aid(1))
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    await env.wait_run(r.json()["run"]["id"])
    assert origs[1].hits > hits[1]
    assert origs[2].hits == hits[2]


async def test_cancel_original_then_list_not_spliced(make_env, files):
    """F10：原画下到一半取消，之后改用列表（关闭原画）：临时文件不会被拼接，最终是完整的列表文件。"""
    env = await make_env()
    await env.set_settings(concurrency=1)
    lst = make_mp4(720, 1280, "h264", mdat=300_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=900_000, seed=2)
    await _setup(env, files, orig=orig, lst=lst, delay=0.03, chunk=16 * 1024)
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    part = env.ctx.config.tmp_dir / f"{aid(1)}_0.part"
    for _ in range(1000):
        if part.exists() and part.stat().st_size > 100_000:
            break
        await asyncio.sleep(0.02)
    assert part.exists()
    await env.client.post(f"{API}/runs/{run_id}/cancel")
    assert (await env.wait_run(run_id))["status"] == "cancelled"
    assert part.exists() and (await env.work(aid(1)))["status"] == "pending"
    await env.set_settings(original_quality=False)
    files.specs["orig-u1"].delay = 0
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "list" and sha(content) == sha(lst) and len(content) == len(lst)
    assert files.specs["list.mp4"].ranges_seen == ["bytes=0-"]


async def test_cancel_list_then_original_not_spliced(make_env, files):
    """反过来：列表下到一半，再次运行时选了原画，原画从头下载。"""
    env = await make_env()
    await env.set_settings(concurrency=1, original_quality=False)
    lst = make_mp4(720, 1280, "h264", mdat=900_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=1_500_000, seed=2)
    await _setup(env, files, orig=orig, lst=lst, delay=0)
    files.specs["list.mp4"].delay = 0.03
    files.specs["list.mp4"].chunk = 16 * 1024
    run_id = (await env.client.post(f"{API}/runs")).json()["id"]
    part = env.ctx.config.tmp_dir / f"{aid(1)}_0.part"
    for _ in range(1000):
        if part.exists() and part.stat().st_size > 100_000:
            break
        await asyncio.sleep(0.02)
    await env.client.post(f"{API}/runs/{run_id}/cancel")
    await env.wait_run(run_id)
    await env.set_settings(original_quality=True)
    await env.run_and_wait()
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and sha(content) == sha(orig)
    assert _download_ranges(files.specs["orig-u1"]) == ["bytes=0-"]


async def test_redownload_keeps_old_on_failure_and_records_source(make_env, files):
    """重新下载按新规则取原画；成功后 source 更新为 original。"""
    env = await make_env()
    await env.set_settings(original_quality=False)
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=200_000, seed=2)
    await _setup(env, files, orig=orig, lst=lst)
    await env.run_and_wait()
    assert (await _file_info(env, aid(1)))[0]["source"] == "list"
    await env.set_settings(original_quality=True)
    w = await env.work(aid(1))
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w["id"]]})
    run = await env.wait_run(r.json()["run"]["id"])
    assert run["status"] == "completed"
    f, content = await _file_info(env, aid(1))
    assert f["source"] == "original" and sha(content) == sha(orig)
    w = await env.work(aid(1))
    assert w["run_id"] == run["id"]


async def test_original_requests_never_carry_cookies(make_env, files):
    """原画探测和下载不带 Cookie：既不带用户的抖音 Cookie，也不带其他响应设置到会话里的 Cookie。"""
    env = await make_env()
    await env.set_settings(concurrency=1)
    lst = make_mp4(720, 1280, "h264", mdat=40_000, seed=1)
    orig = make_mp4(720, 1280, "h264", mdat=200_000, seed=2)
    files.add("first.mp4", lst, resp_headers={"Set-Cookie": "jarcookie=fromserver; Path=/"})
    env.engine.original_base = files.base
    files.add("list.mp4", lst)
    files.add("orig-u2", orig)
    env.engine.add_user(S1, "原画博主", "7001", [
        video(aid(1), files.url("first.mp4"), days_ago=1),  # 没有 uri：只走列表，响应设置了 Cookie
        video(aid(2), files.url("list.mp4"), days_ago=2, uri="u2", width=720, height=1280, size=len(lst)),
    ])
    await env.add_subs(S1)
    await env.run_and_wait()
    assert (await _file_info(env, aid(2)))[0]["source"] == "original"
    seen = files.specs["orig-u2"].headers_seen
    assert len(seen) >= 2 and all("cookie" not in h for h in seen), seen
    assert "abcd1234secretvalue" in files.specs["first.mp4"].headers_seen[0].get("cookie", "")  # 列表仍带 Cookie


def test_list_best_from_raw():
    """清晰度列表最高档：排序与上游一致（长边、FPS、码率、大小），编码取 is_h265 / is_bytevc1。"""
    from app.engine.douyin import list_best

    def rate(h, w, fps, br, size, h265=0):  # noqa: ANN001, ANN202
        return {"FPS": fps, "bit_rate": br, "is_h265": h265,
                "play_addr": {"height": h, "width": w, "data_size": size, "url_list": ["u"]}}

    raw = {"video": {"bit_rate": [rate(1280, 720, 30, 900, 100), rate(1920, 1080, 30, 1500, 300, 1),
                                  rate(1920, 1080, 30, 1200, 280)]}}
    assert list_best(raw) == {"width": 1080, "height": 1920, "size": 300, "codec": "h265"}
    raw = {"video": {"bit_rate": [], "play_addr": {"height": 640, "width": 360, "data_size": 5}}}
    assert list_best(raw) == {"width": 360, "height": 640, "size": 5, "codec": None}
    assert list_best({}) == {"width": None, "height": None, "size": None, "codec": None}
