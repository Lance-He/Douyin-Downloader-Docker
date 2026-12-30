"""A15：文件接口 Range、附件下载、中文文件名、路径越界被拒绝；A16 的落盘文件名。"""

from __future__ import annotations

from urllib.parse import quote

from tests.conftest import blob, sec
from tests.fake_engine import gallery, video

API = "/api/v1"


def aid(n: int) -> str:
    return f"7{n:018d}"


async def _one(env, files, title="中文标题：测试/视频?"):
    data = blob(100_000, 3)
    files.add("f.mp4", data)
    files.add("c.jpeg", b"\xff\xd8\xff" + b"z" * 300, content_type="image/jpeg")
    w = video(aid(1), files.url("f.mp4"), title=title, cover_url=files.url("c.jpeg"))
    env.engine.add_user(sec(1), "作者:甲", "1001", [w])
    await env.add_subs(sec(1))
    await env.run_and_wait()
    row = await env.work(aid(1))
    return row, data


async def test_range_attachment_and_chinese_name(make_env, files):
    env = await make_env()
    row, data = await _one(env, files)
    detail = (await env.client.get(f"{API}/works/{row['id']}")).json()
    f = detail["files"][0]
    assert f["name"] == f"2026-06-01_中文标题：测试视频_{aid(1)}.mp4"
    assert f["mime"] == "video/mp4" and f["size_bytes"] == len(data) and f["exists"] is True
    assert f["url"] == f"/api/v1/works/{row['id']}/files/0"

    r = await env.client.get(f["url"])
    assert r.status_code == 200 and r.content == data
    assert r.headers["content-type"] == "video/mp4" and r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-disposition"].startswith("inline")

    r = await env.client.get(f["url"], headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and r.content == data[100:200]
    assert r.headers["content-range"] == f"bytes 100-199/{len(data)}"
    r = await env.client.get(f["url"], headers={"Range": f"bytes={len(data) - 10}-"})
    assert r.status_code == 206 and r.content == data[-10:]

    r = await env.client.get(f["url"], params={"download": 1})
    cd = r.headers["content-disposition"]
    assert cd.startswith("attachment") and f"filename*=utf-8''{quote(f['name'])}" in cd

    # 封面：ETag + no-cache + 304
    r = await env.client.get(detail["cover_url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "no-cache" and r.headers["etag"]
    r2 = await env.client.get(detail["cover_url"], headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304
    assert "?" not in detail["cover_url"]


async def test_file_missing_and_bad_index(make_env, files):
    env = await make_env()
    row, _ = await _one(env, files)
    assert (await env.client.get(f"{API}/works/{row['id']}/files/5")).json()["error"]["code"] == "not_found"
    assert (await env.client.get(f"{API}/works/{row['id']}/files/-1")).status_code == 404
    assert (await env.client.get(f"{API}/works/{row['id']}/files/abc")).status_code == 422
    rel = await env.db.scalar("SELECT rel_path FROM work_files WHERE work_id=?", (row["id"],))
    (env.ctx.config.download_dir / rel).unlink()
    r = await env.client.get(f"{API}/works/{row['id']}/files/0")
    assert r.status_code == 404 and r.json()["error"]["code"] == "file_missing"
    detail = (await env.client.get(f"{API}/works/{row['id']}")).json()
    assert detail["files"][0]["exists"] is False


async def test_path_traversal_rejected(make_env, files, tmp_path):
    env = await make_env()
    row, _ = await _one(env, files)
    secret = env.ctx.config.data_dir / "app.db"
    assert secret.exists()
    for evil in ("../data/app.db", "..\\data\\app.db", str(secret), "/etc/passwd", ".", ""):
        await env.db.execute("UPDATE work_files SET rel_path=? WHERE work_id=?", (evil, row["id"]))
        r = await env.client.get(f"{API}/works/{row['id']}/files/0")
        assert r.status_code == 404, evil
        assert r.headers["content-type"].startswith("application/json"), evil


async def test_file_names_long_title_illegal_chars_empty(make_env, files):
    """A16：超长中文标题、非法字符、空标题的文件名（落盘后实际检查）。"""
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    files.add("i.jpeg", b"\xff\xd8\xff" + b"0" * 10, content_type="image/jpeg")
    long_title = "超长标题" * 40 + "#话题"
    works = [
        video(aid(1), files.url("v.mp4"), title=long_title),
        video(aid(2), files.url("v.mp4"), title='a<b>c:d"e/f\\g|h?i*j\x01k\nl  m. '),
        video(aid(3), files.url("v.mp4"), title="   "),
        gallery(aid(4), [files.url("i.jpeg")] * 2, title=""),
    ]
    works[2].title = ""
    works[3].title = ""
    env.engine.add_user(sec(1), "名字/带:非法*字符", "77", works)
    await env.add_subs(sec(1))
    run = await env.run_and_wait()
    assert run["status"] == "completed"
    names = {}
    for n in range(1, 5):
        w = await env.work(aid(n))
        rows = await env.db.fetchall("SELECT rel_path FROM work_files WHERE work_id=? ORDER BY idx", (w["id"],))
        names[n] = [r["rel_path"] for r in rows]
        for rel in names[n]:
            assert (env.ctx.config.download_dir / rel).is_file()
            assert len(rel.split("/")[-1].encode()) <= 200
    folder = "名字带非法字符_77"
    assert all(rel.startswith(folder + "/") for v in names.values() for rel in v)
    n1 = names[1][0].split("/")[-1]
    assert n1.startswith("2026-06-01_" + "超长标题" * 12 + "超长") and n1.endswith(f"_{aid(1)}.mp4")
    assert names[2][0].split("/")[-1] == f"2026-06-01_abcdefghijk l m_{aid(2)}.mp4"
    assert names[3][0].split("/")[-1] == f"2026-06-01_{aid(3)}.mp4"
    assert [r.split("/")[-1] for r in names[4]] == [f"2026-06-01_{aid(4)}_01.jpeg", f"2026-06-01_{aid(4)}_02.jpeg"]
