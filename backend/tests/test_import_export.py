"""F12：订阅导出 / 导入。"""

from __future__ import annotations

import csv
import io

import pytest

from app import importer
from app.engine import RequestFailed
from tests.conftest import sec

API = "/api/v1"


def url(s: str) -> str:
    return f"https://www.douyin.com/user/{s}"


async def _export(env) -> tuple[bytes, list[list[str]]]:
    r = await env.client.get(f"{API}/subscriptions/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="douyin-subscriptions-20261229.csv"'
    raw = r.content
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    return raw, rows


async def _preview(env, text: str) -> dict:
    r = await env.client.post(f"{API}/subscriptions/import/preview", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


async def _import_preview(env, preview: dict) -> dict:
    items = [{"sec_user_id": i["sec_user_id"], "nickname": i["nickname"], "remark": i["remark"],
              "enabled": i["enabled"]} for i in preview["items"] if i["status"] == "new"]
    r = await env.client.post(f"{API}/subscriptions/import", json={"items": items})
    assert r.status_code == 200, r.text
    return r.json()


TRICKY = [
    ("=HYPERLINK(\"x\")", "+1", True),
    ("-负号开头", "@提及", False),
    ("\t制表符开头", "\r回车开头", True),
    ("带,逗号", "带\"引号\"和\n换行", True),
    ("'本来就有引号", "'=已经带前缀", False),
    ("普通昵称", "", True),
]


async def test_export_import_roundtrip(make_env):
    env = await make_env()
    ids = await env.add_subs(*(sec(i) for i in range(1, 7)))
    for sid, (nick, remark, enabled) in zip(ids, TRICKY):
        await env.db.execute("UPDATE subscriptions SET nickname=?, remark=?, enabled=? WHERE id=?",
                             (nick, remark, 1 if enabled else 0, sid))
    raw, rows = await _export(env)
    assert rows[0] == ["主页链接", "昵称", "备注", "启用"]
    assert b"\r\n" in raw
    by_url = {r[0]: r for r in rows[1:]}
    r1 = by_url[url(sec(1))]
    assert r1[1] == "'=HYPERLINK(\"x\")" and r1[2] == "'+1" and r1[3] == "是"
    r2 = by_url[url(sec(2))]
    assert r2[1] == "'-负号开头" and r2[2] == "'@提及" and r2[3] == "否"
    r3 = by_url[url(sec(3))]
    assert r3[1] == "'\t制表符开头" and r3[2] == "'\r回车开头"
    assert by_url[url(sec(4))][2] == "带\"引号\"和\n换行"
    r5 = by_url[url(sec(5))]
    assert r5[1] == "'本来就有引号" and r5[2] == "''=已经带前缀"
    # 在另一个空实例导入：内容不变
    env2 = await make_env(name="env2")
    pv = await _preview(env2, raw.decode("utf-8"))  # 前端按 UTF-8 解码，BOM 保留在文本里
    assert pv["counts"] == {"new": 6, "exists": 0, "duplicate": 0, "invalid": 0, "error": 0}
    assert [i["line"] for i in pv["items"]] == [1, 2, 3, 4, 5, 6]
    assert await env2.db.scalar("SELECT COUNT(*) FROM subscriptions") == 0  # 预览不写库
    res = await _import_preview(env2, pv)
    assert res["added"] == 6 and all(r["status"] == "added" for r in res["results"])
    got = {r["sec_user_id"]: (r["nickname"], r["remark"], bool(r["enabled"]))
           for r in await env2.db.fetchall("SELECT * FROM subscriptions")}
    assert got == {sec(i + 1): t for i, t in enumerate(TRICKY)}
    raw2, _ = await _export(env2)
    assert raw2 == raw


async def test_import_csv_variants(make_env):
    env = await make_env()
    await env.add_subs(sec(1))
    await env.db.execute("UPDATE subscriptions SET remark='原备注', enabled=0")
    # 列顺序可变，只有“主页链接”必需；CRLF；带 BOM
    text = ("\ufeff备注,主页链接\r\n"
            f"新备注,{url(sec(1))}\r\n"
            f"二,{url(sec(2))}?from=share\r\n"
            f"重复,{url(sec(2))}\r\n"
            "坏,https://example.com/x\r\n"
            ",\r\n"
            f"三,{url(sec(3))}\r\n")
    pv = await _preview(env, text)
    st = [(i["line"], i["status"]) for i in pv["items"]]
    assert st == [(1, "exists"), (2, "new"), (3, "duplicate"), (4, "invalid"), (6, "new")]
    ex = pv["items"][0]
    assert ex["remark"] == "原备注" and ex["enabled"] is False and ex["subscription_id"] == 1  # 保留现有
    assert pv["items"][1]["remark"] == "二" and pv["items"][1]["enabled"] is True
    assert pv["items"][1]["url"] == url(sec(2)) and pv["items"][1]["nickname"] is None
    assert pv["counts"] == {"new": 2, "exists": 1, "duplicate": 1, "invalid": 1, "error": 0}
    # 启用列取值
    pv = await _preview(env, f"主页链接,启用\n{url(sec(4))},否\n{url(sec(5))},maybe\n{url(sec(6))},\n")
    assert [(i["status"], i["enabled"]) for i in pv["items"]] == [("new", False), ("invalid", True), ("new", True)]
    # 确认导入：已存在的保留现有备注和启用状态
    r = await env.client.post(f"{API}/subscriptions/import", json={"items": [
        {"sec_user_id": sec(1), "remark": "覆盖?", "enabled": True},
        {"sec_user_id": sec(7), "nickname": "导入的昵称", "remark": "r", "enabled": False},
        {"sec_user_id": sec(7)},
        {"sec_user_id": "bad"},
    ]})
    res = r.json()
    assert [x["status"] for x in res["results"]] == ["exists", "added", "exists", "invalid"] and res["added"] == 1
    s1 = await env.db.fetchone("SELECT remark, enabled FROM subscriptions WHERE sec_user_id=?", (sec(1),))
    assert (s1["remark"], s1["enabled"]) == ("原备注", 0)
    s7 = (await env.client.get(f"{API}/subscriptions/{res['results'][1]['subscription_id']}")).json()
    assert (s7["nickname"], s7["remark"], s7["enabled"], s7["state"]) == ("导入的昵称", "r", False, "pending")


async def test_import_txt_and_short_links(make_env):
    env = await make_env()
    env.engine.short_links.update({"ok1": sec(11), "ok2": sec(12)})
    env.engine.short_errors["net"] = RequestFailed("网络错误")
    text = ("  \n"
            f"{url(sec(10))}\n"
            "看看这个博主 https://v.douyin.com/ok1/ 复制打开抖音\n"
            "https://v.douyin.com/net/\n"
            "https://v.douyin.com/nope/\n"
            "随便一行\n"
            "https://v.douyin.com/ok2/\r\n")
    pv = await _preview(env, text)
    st = [(i["line"], i["status"], i["sec_user_id"]) for i in pv["items"]]
    assert st == [(2, "new", sec(10)), (3, "new", sec(11)), (4, "error", None), (5, "invalid", None),
                  (6, "invalid", None), (7, "new", sec(12))]
    assert pv["items"][1]["input"].startswith("看看这个博主")
    assert pv["items"][2]["message"]


async def test_import_short_link_limit(make_env):
    env = await make_env()
    for i in range(60):
        env.engine.short_links[f"s{i}"] = sec(100 + i)
    text = "\n".join(f"https://v.douyin.com/s{i}/" for i in range(60))
    pv = await _preview(env, text)
    assert pv["counts"]["new"] == 50 and pv["counts"]["error"] == 10
    assert all("50" in i["message"] for i in pv["items"][50:])


async def test_import_gb18030_decoded_by_frontend(make_env):
    """Excel 另存的 GB18030 CSV 由前端解码后再提交：中文昵称、备注正常。"""
    env = await make_env()
    raw = f"主页链接,昵称,备注,启用\r\n{url(sec(1))},中文昵称,备注𠀀,是\r\n".encode("gb18030")
    pv = await _preview(env, raw.decode("gb18030"))
    assert pv["items"][0]["nickname"] == "中文昵称" and pv["items"][0]["remark"] == "备注𠀀"


async def test_import_limits(make_env):
    env = await make_env()
    for text in ("", "   \n\n"):
        r = await env.client.post(f"{API}/subscriptions/import/preview", json={"text": text})
        assert r.status_code == 422 and "text" in r.json()["error"]["fields"]
    lines = "\n".join(url(f"MS4wLjABAAAA{i:030d}") for i in range(2001))
    r = await env.client.post(f"{API}/subscriptions/import/preview", json={"text": lines})
    assert r.status_code == 422 and "2000" in r.json()["error"]["fields"]["text"]
    r = await env.client.post(f"{API}/subscriptions/import/preview",
                              json={"text": "主页链接\n" + lines})
    assert r.status_code == 422
    ok = "\n".join(url(f"MS4wLjABAAAA{i:030d}") for i in range(2000))
    pv = await _preview(env, ok)
    assert pv["counts"]["new"] == 2000
    r = await env.client.post(f"{API}/subscriptions/import/preview", json={"text": "x" * (2 * 1024 * 1024 + 1)})
    assert r.status_code == 422 and "2 MB" in r.json()["error"]["fields"]["text"]
    r = await env.client.post(f"{API}/subscriptions/import", json={"items": []})
    assert r.status_code == 422
    items = [{"sec_user_id": f"MS4wLjABAAAA{i:030d}"} for i in range(2001)]
    r = await env.client.post(f"{API}/subscriptions/import", json={"items": items})
    assert r.status_code == 422
    res = (await env.client.post(f"{API}/subscriptions/import", json={"items": items[:2000]})).json()
    assert res["added"] == 2000
    assert await env.db.scalar("SELECT COUNT(*) FROM subscriptions") == 2000


async def test_import_is_atomic(make_env, monkeypatch):
    """确认导入在一个事务里完成：中途出错时一条都不写入。"""
    env = await make_env()
    from app.api import subscriptions as mod

    real = mod.insert_subscription
    n = 0

    async def flaky(*a, **k):  # noqa: ANN002, ANN003, ANN202
        nonlocal n
        n += 1
        if n == 3:
            raise RuntimeError("boom")
        return await real(*a, **k)

    monkeypatch.setattr(mod, "insert_subscription", flaky)
    try:
        r = await env.client.post(f"{API}/subscriptions/import",
                                  json={"items": [{"sec_user_id": sec(i)} for i in range(1, 6)]})
        assert r.status_code == 500
    except RuntimeError as e:  # ASGITransport 默认把应用异常抛给调用方
        assert str(e) == "boom"
    assert n == 3
    assert await env.db.scalar("SELECT COUNT(*) FROM subscriptions") == 0


async def test_import_relinks_old_works(make_env, files):
    """导入重新订阅：已有作品按作者重新关联（与 batch 相同）。"""
    env = await make_env()
    sid = (await env.add_subs(sec(1)))[0]
    await env.db.execute(
        "INSERT INTO works(aweme_id, subscription_id, author_sec_user_id, type, published_at, status, folder, "
        "created_at) VALUES('7000000000000000999', ?, ?, 'video', '2026-01-01T00:00:00+00:00', 'completed', "
        "'f_1', '2026-01-01T00:00:00+00:00')", (sid, sec(1)))
    await env.client.delete(f"{API}/subscriptions/{sid}")
    res = (await env.client.post(f"{API}/subscriptions/import", json={"items": [{"sec_user_id": sec(1)}]})).json()
    new_id = res["results"][0]["subscription_id"]
    w = await env.db.fetchone("SELECT subscription_id FROM works")
    assert w["subscription_id"] == new_id
    s = await env.db.fetchone("SELECT folder FROM subscriptions WHERE id=?", (new_id,))
    assert s["folder"] == "f_1"


@pytest.mark.parametrize("value", ["=1", "+a", "-b", "@c", "\td", "\re", "'=f", "''=g", "'plain", "plain"])
def test_protect_roundtrip(value):
    assert importer.unprotect(importer.protect(value)) == value
    assert not importer.protect(value).startswith(importer.FORMULA)
