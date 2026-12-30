"""A10：列表请求失败不会被当成“没有更多作品”；游标不变、连续空页时能停止。

前半部分测纯翻页逻辑；后半部分把上游 Account 的网络请求替换成固定响应，
验证适配层 + 上游 Extractor 的实际解析结果（不访问网络）。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from app.config import Config
from app.engine import NotLoggedIn, PaginationError, ParseError, RemoteWork, RequestFailed
from app.engine.paging import page_limit, paginate
from tests.conftest import blob, sec
from tests.fake_engine import video


async def _parse(items):
    return [RemoteWork(aweme_id=str(i), title="", type="video", published_at=datetime.now(UTC), duration=None,
                       share_url="", is_top=False, cover_url=None, files=[]) for i in items]


def fetcher(responses):
    calls = []

    async def fetch(cursor):
        calls.append(cursor)
        r = responses[len(calls) - 1]
        return r(cursor) if callable(r) else r

    return fetch, calls


def ok(items, cursor, more):
    return {"status_code": 0, "aweme_list": items, "max_cursor": cursor, "has_more": more}


async def collect(fetch, remote=None):
    return [p async for p in paginate(fetch, _parse, remote)]


async def test_normal_end():
    fetch, calls = fetcher([ok([1, 2], 100, 1), ok([3], 50, 0)])
    pages = await collect(fetch)
    assert [[w.aweme_id for w in p] for p in pages] == [["1", "2"], ["3"]]
    assert calls == [0, 100]


async def test_request_failure_raises_not_end():
    fetch, _ = fetcher([ok([1], 100, 1), None])
    gen = paginate(fetch, _parse, None)
    assert len(await gen.__anext__()) == 1
    with pytest.raises(RequestFailed):
        await gen.__anext__()


async def test_not_logged_in_and_parse_errors():
    for raw, exc in [
        ({"status_code": 0, "has_more": 0}, NotLoggedIn),
        ({"status_code": 0, "aweme_list": None, "has_more": 0, "max_cursor": 0}, ParseError),
        ({"status_code": 0, "aweme_list": [], "max_cursor": 0}, ParseError),
        ({"aweme_list": []}, ParseError),
        ({"status_code": 8, "status_msg": "rate limited"}, RequestFailed),
        ({"status_code": 8, "status_msg": "用户未登录"}, NotLoggedIn),
        ({"status_code": 2483, "status_msg": "请先登录后再操作"}, NotLoggedIn),
        ("not a dict", ParseError),
    ]:
        fetch, _ = fetcher([raw])
        with pytest.raises(exc):
            await collect(fetch)


async def test_cursor_not_advancing_stops():
    fetch, calls = fetcher([ok([1], 100, 1), ok([2], 100, 1), ok([3], 100, 1)])
    with pytest.raises(PaginationError, match="游标"):
        await collect(fetch)
    assert len(calls) == 2


async def test_empty_pages():
    # 空页但游标前进：继续；连续 3 个空页报错
    fetch, calls = fetcher([ok([], 10, 1), ok([], 20, 1), ok([1], 30, 1), ok([], 40, 1), ok([], 50, 1),
                            ok([], 60, 1), ok([9], 70, 0)])
    with pytest.raises(PaginationError, match="连续 3 页"):
        await collect(fetch)
    assert len(calls) == 6
    fetch, _ = fetcher([ok([], 10, 1), ok([], 20, 1), ok([5], 30, 0)])
    pages = await collect(fetch)
    assert [[w.aweme_id for w in p] for p in pages] == [["5"]]


async def test_page_limit():
    assert page_limit(None) == 2000 and page_limit(-1) == 2000
    assert page_limit(0) == 50 and page_limit(180) == 80
    fetch, calls = fetcher([(lambda c: ok([c], c + 1, 1))] * 100)
    with pytest.raises(PaginationError, match="上限"):
        await collect(fetch, remote=0)
    assert len(calls) == 50


async def test_list_failure_keeps_backfill_zero(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "博主", "1", [video(f"7{i:018d}", files.url("v.mp4")) for i in range(6)])
    for exc in (RequestFailed("x"), PaginationError("游标没有前进"), ParseError("y")):
        env.engine.page_errors[sec(1)] = {1: exc}
        await env.add_subs(sec(1))
        run = await env.run_and_wait()
        assert run["status"] == "partial"
        assert await env.db.scalar("SELECT backfill_done FROM subscriptions") == 0
    env.engine.page_errors.clear()
    await env.run_and_wait()
    assert await env.db.scalar("SELECT backfill_done FROM subscriptions") == 1


# ---- 上游适配层（真实上游代码，替换掉网络请求） -------------------------------

AUTHOR = {"nickname": "上游作者", "uid": "9988", "sec_uid": "MS4wLjABAAAAupstream", "unique_id": "",
          "signature": "", "user_age": -1}


def raw_video(aweme_id, desc="", is_top=0):
    return {
        "aweme_id": aweme_id, "desc": desc, "create_time": 1767225600, "is_top": is_top, "author": AUTHOR,
        "video": {
            "play_addr": {"uri": f"v0200uri{aweme_id}", "url_list": ["https://cdn.example/a.mp4"]},
            "bit_rate": [
                {"FPS": 30, "bit_rate": 1000, "play_addr": {"data_size": 100, "height": 1280, "width": 720,
                                                             "url_list": ["https://cdn.example/low.mp4"]}},
                {"FPS": 30, "bit_rate": 2000, "play_addr": {"data_size": 200, "height": 1920, "width": 1080,
                                                             "url_list": ["https://cdn.example/hi1.mp4",
                                                                          "https://cdn.example/hi2.mp4"]}},
            ],
            "duration": 15400, "cover": {"url_list": ["https://p.example/cover.jpeg"]},
            "dynamic_cover": {"url_list": []},
        },
        "images": None, "statistics": {"digg_count": 1}, "music": None, "text_extra": [], "video_tag": [],
    }


def raw_gallery(aweme_id, live=False):
    imgs = [{"url_list": ["https://p.example/1.webp", "https://p.example/1.jpeg"]},
            {"url_list": ["https://p.example/2.jpeg"]}]
    if live:
        imgs[0]["video"] = {"bit_rate": [{"FPS": 30, "bit_rate": 1, "play_addr": {
            "data_size": 1, "height": 100, "width": 100, "url_list": ["https://lv.example/1.mp4"]}}],
            "play_addr": {"uri": "x", "url_list": ["https://lv.example/1.mp4"]}}
    return {"aweme_id": aweme_id, "desc": "图集标题 #话题", "create_time": 1767225600, "is_top": 0,
            "author": AUTHOR, "images": imgs, "video": {"duration": 9000}, "statistics": {}, "music": None,
            "text_extra": [], "video_tag": []}


@pytest.fixture
def upstream_engine(tmp_path, monkeypatch):
    from app.engine.douyin import UpstreamDouyinEngine

    eng = UpstreamDouyinEngine(Config(data_dir=tmp_path / "d", download_dir=tmp_path / "dl"))

    async def no_refresh():
        return None

    monkeypatch.setattr(eng, "_refresh_params", no_refresh)
    return eng


async def test_upstream_adapter_parses_pages(upstream_engine, monkeypatch):
    eng = upstream_engine
    await eng.set_cookie("sessionid_ss=abc123456789; UIFID=uuu")
    pages = [
        {"status_code": 0, "has_more": 1, "max_cursor": 111,
         "aweme_list": [raw_video("7100000000000000001", "置顶标题", is_top=1), raw_video("7100000000000000002", ""),
                        {"no_id": True}]},
        {"status_code": 0, "has_more": 0, "max_cursor": 50,
         "aweme_list": [raw_gallery("7100000000000000003"), raw_gallery("7100000000000000004", live=True)]},
    ]
    calls = []

    async def fake_fetch(self, cursor):
        calls.append(cursor)
        return pages[len(calls) - 1]

    monkeypatch.setattr(eng._u["Pager"], "fetch", fake_fetch)
    got = [p async for p in eng.iter_pages(sec(1), 4)]
    assert calls == [0, 111]
    p1, p2 = got
    v1, v2 = p1
    assert v1.aweme_id == "7100000000000000001" and v1.type == "video" and v1.is_top is True
    assert v1.title == "置顶标题" and v1.duration == 15 and v1.files[0].url == "https://cdn.example/hi2.mp4"
    assert v1.files[0].key == "v0200uri7100000000000000001" and v1.cover_url == "https://p.example/cover.jpeg"
    assert v1.author_name == "上游作者" and v1.published_at == datetime.fromtimestamp(1767225600, UTC)
    assert v1.share_url == "https://www.douyin.com/video/7100000000000000001"
    assert v2.title == ""  # 空标题不被上游替换为作品 ID
    g, live = p2
    assert g.type == "gallery" and [f.url for f in g.files] == ["https://p.example/1.jpeg", "https://p.example/2.jpeg"]
    assert all(f.kind == "image" for f in g.files) and g.duration is None and g.cover_url == "https://p.example/1.jpeg"
    assert live.type == "live_photo" and [f.kind for f in live.files] == ["video", "image"]
    assert live.files[0].url == "https://lv.example/1.mp4"
    assert "Range" not in eng.download_headers()
    assert eng.download_headers().get("Cookie", "").startswith("sessionid_ss=abc123456789")


async def test_upstream_adapter_request_failure(upstream_engine, monkeypatch):
    eng = upstream_engine
    await eng.set_cookie("sessionid_ss=abc123456789")

    async def failing(self, cursor):
        return None if cursor else {"status_code": 0, "has_more": 1, "max_cursor": 5,
                                    "aweme_list": [raw_video("7100000000000000009")]}

    monkeypatch.setattr(eng._u["Pager"], "fetch", failing)
    gen = eng.iter_pages(sec(1))
    assert len(await gen.__anext__()) == 1
    with pytest.raises(RequestFailed):
        await gen.__anext__()


async def test_upstream_adapter_profile_and_detail(upstream_engine, monkeypatch):
    eng = upstream_engine
    await eng.set_cookie("")

    def make_run(raw):
        async def run(self, *a, **k):
            self.last_raw = raw
        return run

    monkeypatch.setattr(eng._u["UserReq"], "run", make_run({"status_code": 0, "user": {
        "nickname": "主页昵称", "uid": 123, "aweme_count": -1,
        "avatar_larger": {"url_list": ["https://p.example/avatar.jpeg"]}}}))
    p = await eng.get_profile(sec(1))
    assert (p.nickname, p.uid, p.aweme_count, p.avatar_url) == ("主页昵称", "123", None, "https://p.example/avatar.jpeg")
    monkeypatch.setattr(eng._u["UserReq"], "run", make_run(None))
    with pytest.raises(RequestFailed):
        await eng.get_profile(sec(1))

    from app.engine import WorkGone

    monkeypatch.setattr(eng._u["DetailReq"], "run", make_run({"status_code": 0, "aweme_detail": None}))
    with pytest.raises(WorkGone):
        await eng.get_work("7100000000000000001")
    monkeypatch.setattr(eng._u["DetailReq"], "run", make_run(
        {"status_code": 0, "aweme_detail": raw_video("7100000000000000001", "详情")}))
    w = await eng.get_work("7100000000000000001")
    assert w.title == "详情" and w.type == "video"
    monkeypatch.setattr(eng._u["DetailReq"], "run", make_run({"status_code": 0}))
    with pytest.raises(NotLoggedIn):
        await eng.get_work("7100000000000000001")
    # status_code != 0 且 status_msg 表明未登录：归为 NotLoggedIn；其他错误仍是 RequestFailed
    login = {"status_code": 8, "status_msg": "用户未登录"}
    other = {"status_code": 8, "status_msg": "系统繁忙"}
    monkeypatch.setattr(eng._u["DetailReq"], "run", make_run(login))
    with pytest.raises(NotLoggedIn):
        await eng.get_work("7100000000000000001")
    monkeypatch.setattr(eng._u["DetailReq"], "run", make_run(other))
    with pytest.raises(RequestFailed):
        await eng.get_work("7100000000000000001")
    monkeypatch.setattr(eng._u["UserReq"], "run", make_run(login))
    with pytest.raises(NotLoggedIn):
        await eng.get_profile(sec(1))
    monkeypatch.setattr(eng._u["UserReq"], "run", make_run(other))
    with pytest.raises(RequestFailed):
        await eng.get_profile(sec(1))


async def test_upstream_globals_reset_on_cookie_change(upstream_engine):
    eng = upstream_engine
    await eng.set_cookie("sessionid_ss=first111111; UIFID=uifid-first")
    api = eng._u["API"]
    assert api.params["uifid"] == "uifid-first"
    api.params["msToken"] = "old-token"
    await eng.set_cookie("sessionid_ss=second22222")
    assert api.params["msToken"] == "" and api.params["uifid"] == ""
    assert "first111111" not in eng.download_headers().get("Cookie", "")
    assert eng._u["DOWNLOAD_HEADERS"].get("Cookie", "").startswith("sessionid_ss=second22222")


async def test_upstream_adapter_empty_body_means_cookie_rejected(upstream_engine, monkeypatch):
    """真实行为（2026-12 实测）：Cookie 无效时返回 200 + 空内容。经过真实上游请求代码验证。"""
    from types import SimpleNamespace

    from src.interface import template

    async def no_wait(*a, **k):
        return None

    monkeypatch.setattr(template, "wait", no_wait)
    monkeypatch.setattr("src.tools.retry.wait", no_wait)
    eng = upstream_engine
    await eng.set_cookie("sessionid_ss=abc123456789")
    page = {"status_code": 0, "has_more": 1, "max_cursor": 5, "aweme_list": [raw_video("7100000000000000009")]}
    script: list = []
    calls = []

    def respond(body):
        def bad_json():
            raise json.JSONDecodeError("empty", "", 0)

        content = json.dumps(body).encode() if body is not None else b""
        return SimpleNamespace(status_code=200, content=content, url="https://x", headers={},
                               raise_for_status=lambda: None, json=(lambda: body) if body is not None else bad_json)

    async def fake_get(*a, **k):
        calls.append(1)
        return respond(script.pop(0) if script else None)

    monkeypatch.setattr(eng._param.client, "get", fake_get)
    with pytest.raises(NotLoggedIn):
        await eng.get_profile(sec(1))
    assert len(calls) == 4  # 首次 + 3 次重试
    with pytest.raises(NotLoggedIn):
        await eng.get_work("7100000000000000001")
    with pytest.raises(NotLoggedIn):
        await eng.iter_pages(sec(1)).__anext__()
    # 第一页成功、第二页才为空：Cookie 可用，按普通请求失败处理
    script.append(page)
    gen = eng.iter_pages(sec(1))
    assert len(await gen.__anext__()) == 1
    with pytest.raises(RequestFailed):
        await gen.__anext__()
