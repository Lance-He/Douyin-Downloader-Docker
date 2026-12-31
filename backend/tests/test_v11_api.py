"""F13 与 1.1.0 其他接口变化：作品按下载日期、按任务筛选；概览“今天”按服务器时区跨日；
WorkDetail 新字段；下次运行预览；日志里的博主名；版本号。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app import VERSION
from app.engine import RequestFailed
from tests.conftest import blob, sec
from tests.fake_clock import FakeClock
from tests.fake_engine import gallery, video

API = "/api/v1"


def aid(n: int) -> str:
    return f"74{n:017d}"


async def test_version(make_env):
    env = await make_env(login=False)
    assert VERSION == "1.2.1"
    assert (await env.client.get(f"{API}/health")).json()["version"] == "1.2.1"


async def test_downloaded_filters_and_today(make_env, files):
    # 服务器时区 Asia/Shanghai。15:30 UTC = 23:30 北京时间（12-29）
    clock = FakeClock(datetime(2026, 12, 29, 15, 30, tzinfo=UTC))
    env = await make_env(clock=clock)
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "甲", "1", [video(aid(1), files.url("v.mp4"))])
    env.engine.add_user(sec(2), "乙", "2", [video(aid(2), files.url("v.mp4"))])
    await env.add_subs(sec(1))
    run1 = await env.run_and_wait()
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["today"] == {"works": 1, "subscriptions": 1}
    # 跨过北京时间零点（16:00 UTC）
    clock.set(datetime(2026, 12, 29, 16, 10, tzinfo=UTC))
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["today"] == {"works": 0, "subscriptions": 0}
    await env.add_subs(sec(2))
    env.engine.users[sec(1)].works.insert(0, video(aid(3), files.url("v.mp4")))
    env.engine.users[sec(1)].works[0].published_at = env.engine.users[sec(1)].works[1].published_at.replace(
        year=2027)
    run2 = await env.run_and_wait()
    assert run2["works_completed"] == 2
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["today"] == {"works": 2, "subscriptions": 2}
    # 重新下载也算今天
    clock.advance(60)
    w1 = await env.work(aid(1))
    r = await env.client.post(f"{API}/works/retry", json={"ids": [w1["id"]]})
    run3 = await env.wait_run(r.json()["run"]["id"])
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["today"] == {"works": 3, "subscriptions": 2}
    assert len(d["recent_works"]) == 3

    async def ids(**params) -> list[str]:  # noqa: ANN003
        r = await env.client.get(f"{API}/works", params=params)
        assert r.status_code == 200, r.text
        return sorted(w["aweme_id"] for w in r.json()["items"])

    assert await ids(downloaded_from="2026-12-30", downloaded_to="2026-12-30") == [aid(1), aid(2), aid(3)]
    assert await ids(downloaded_to="2026-12-29") == []
    # aid(1) 第一次在 12-29 23:30（北京）下载，重新下载后 downloaded_at 与 run_id 更新为最后一次
    assert await ids(run_id=run1["id"]) == []
    assert await ids(run_id=run2["id"]) == [aid(2), aid(3)]
    assert await ids(run_id=run3["id"]) == [aid(1)]
    assert await ids(run_id=run3["id"], downloaded_from="2026-12-30") == [aid(1)]
    assert await ids(run_id=9999) == []
    r = await env.client.get(f"{API}/works", params={"downloaded_from": "12/30"})
    assert r.status_code == 422 and "downloaded_from" in r.json()["error"]["fields"]
    r = await env.client.get(f"{API}/works", params={"run_id": "x"})
    assert r.status_code == 422 and "run_id" in r.json()["error"]["fields"]
    r = await env.client.get(f"{API}/works", params={"sort": "downloaded_at", "order": "asc"})
    assert [w["aweme_id"] for w in r.json()["items"]][-1] == aid(1)


async def test_today_boundary_at_utc_midnight(make_env, files):
    """北京时间 07:59 与 08:00 都属于同一天（UTC 零点不是日界）。"""
    clock = FakeClock(datetime(2026, 12, 29, 23, 59, tzinfo=UTC))  # 北京 12-30 07:59
    env = await make_env(clock=clock)
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "甲", "1", [video(aid(1), files.url("v.mp4"))])
    await env.add_subs(sec(1))
    await env.run_and_wait()
    clock.set(datetime(2026, 12, 30, 0, 30, tzinfo=UTC))  # 北京 08:30，UTC 已跨日
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["today"] == {"works": 1, "subscriptions": 1}


async def test_work_detail_fields(make_env, files):
    env = await make_env()
    assets = Path(__file__).parent / "assets"
    files.add("va.mp4", (assets / "video_a.mp4").read_bytes())
    files.add("img.jpeg", (assets / "image_1.jpeg").read_bytes(), content_type="image/jpeg")
    files.add("live.mp4", (assets / "live_clip.mp4").read_bytes())
    env.engine.add_user(sec(1), "甲", "1", [
        video(aid(1), files.url("va.mp4")),
        gallery(aid(2), [files.url("img.jpeg"), files.url("live.mp4")], live=[False, True]),
    ])
    await env.add_subs(sec(1))
    await env.run_and_wait()
    w = await env.work(aid(1))
    d = (await env.client.get(f"{API}/works/{w['id']}")).json()
    f = d["files"][0]
    assert set(f) == {"index", "name", "mime", "size_bytes", "url", "exists", "width", "height", "codec", "source"}
    assert (f["width"], f["height"], f["codec"], f["source"]) == (360, 640, "h264", "list")
    g = await env.work(aid(2))
    d = (await env.client.get(f"{API}/works/{g['id']}")).json()
    assert [(x["width"], x["height"], x["codec"], x["source"]) for x in d["files"]] == \
        [(360, 480, None, None), (360, 480, "h264", "list")]
    # 损坏的文件：读不出留空，不影响使用；只解析一次
    p = env.ctx.config.download_dir / (await env.db.fetchone("SELECT rel_path FROM work_files WHERE work_id=?",
                                                              (w["id"],)))["rel_path"]
    p.write_bytes(b"broken")
    await env.db.execute("UPDATE work_files SET probed=0, width=NULL, height=NULL, codec=NULL, size_bytes=6 "
                         "WHERE work_id=?", (w["id"],))
    d = (await env.client.get(f"{API}/works/{w['id']}")).json()
    assert (d["files"][0]["width"], d["files"][0]["codec"], d["files"][0]["exists"]) == (None, None, True)
    assert (await env.db.fetchone("SELECT probed FROM work_files WHERE work_id=?", (w["id"],)))["probed"] == 1
    # 文件不在磁盘：exists=false，不补读
    p.unlink()
    await env.db.execute("UPDATE work_files SET probed=0 WHERE work_id=?", (w["id"],))
    d = (await env.client.get(f"{API}/works/{w['id']}")).json()
    assert d["files"][0]["exists"] is False
    assert (await env.db.fetchone("SELECT probed FROM work_files WHERE work_id=?", (w["id"],)))["probed"] == 0


async def test_settings_next_run_preview(make_env):
    clock = FakeClock(datetime(2026, 12, 28, 2, 0, tzinfo=UTC))  # 北京时间周一 10:00
    env = await make_env(clock=clock)
    q = f"{API}/settings/next-run"
    r = await env.client.get(q, params={"window_start": "01:00", "window_end": "06:00", "weekdays": "1,2,3"})
    assert r.json() == {"next_run_at": "2026-12-29T01:00:00+08:00"}
    r = await env.client.get(q, params={"window_start": "09:00", "window_end": "11:00", "weekdays": "1"})
    assert r.json() == {"next_run_at": "2026-12-28T10:00:00+08:00"}  # 正处于时段内且未触发：就是现在
    r = await env.client.get(q, params={"window_start": "23:00", "window_end": "02:00", "weekdays": "7"})
    assert r.json() == {"next_run_at": "2027-01-03T23:00:00+08:00"}
    # 不写入
    assert (await env.client.get(f"{API}/settings")).json()["schedule"]["window_start"] == "01:00"
    for params, field in (({"window_start": "1:00", "window_end": "06:00", "weekdays": "1"}, "window_start"),
                          ({"window_start": "01:00", "window_end": "01:00", "weekdays": "1"}, "window_end"),
                          ({"window_start": "01:00", "window_end": "06:00", "weekdays": ""}, "weekdays"),
                          ({"window_start": "01:00", "window_end": "06:00", "weekdays": "0,8"}, "weekdays"),
                          ({"window_start": "01:00", "window_end": "06:00", "weekdays": "a"}, "weekdays"),
                          ({"window_start": "01:00", "window_end": "06:00"}, "weekdays")):
        r = await env.client.get(q, params=params)
        assert r.status_code == 422 and field in r.json()["error"]["fields"], (params, r.text)


async def test_settings_original_quality(make_env):
    env = await make_env()
    s = (await env.client.get(f"{API}/settings")).json()
    assert s["download"]["original_quality"] is True
    s["download"]["original_quality"] = False
    r = await env.client.put(f"{API}/settings", json=s)
    assert r.status_code == 200 and r.json()["download"]["original_quality"] is False
    assert (await env.client.get(f"{API}/settings")).json()["download"]["original_quality"] is False
    s["download"]["original_quality"] = "x"
    r = await env.client.put(f"{API}/settings", json=s)
    assert r.status_code == 422 and "download.original_quality" in r.json()["error"]["fields"]


async def test_log_subscription_name_after_profile(make_env, files):
    """“开始处理博主”取到昵称后再写；取主页失败时用备注，再没有用“主页链接末 6 位”。"""
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    s1, s2, s3 = sec(1), "MS4wLjABAAAAremarkUser0000000000000abcdef", "MS4wLjABAAAAnoRemark000000000000000ghijkl"
    env.engine.add_user(s1, "真名", "1", [video(aid(1), files.url("v.mp4"))])
    env.engine.add_user(s2, "x", "2", [])
    env.engine.add_user(s3, "y", "3", [])
    env.engine.profile_errors[s2] = RequestFailed("私密")
    env.engine.profile_errors[s3] = RequestFailed("私密")
    ids = await env.add_subs(s1, s2, s3)
    await env.client.patch(f"{API}/subscriptions/{ids[1]}", json={"remark": "我的备注"})
    run = await env.run_and_wait()
    logs = [r["message"] for r in await env.db.fetchall("SELECT message FROM run_logs WHERE run_id=?",
                                                        (run["id"],))]
    starts = [m for m in logs if m.startswith("开始处理博主")]
    assert starts == ["开始处理博主：真名", "开始处理博主：我的备注", "开始处理博主：主页链接末 6 位 ghijkl"]
    assert [i["name"] for i in run["items"]] == ["真名", "我的备注", "主页链接末 6 位 ghijkl"]
