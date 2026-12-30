"""A3：批量添加，以及订阅增删改查的接口格式。"""

from __future__ import annotations

from app.engine import RequestFailed
from tests.conftest import sec

API = "/api/v1"
SUB_KEYS = {"id", "sec_user_id", "url", "uid", "nickname", "avatar_url", "remark", "enabled", "state",
            "remote_count", "counts", "size_bytes", "last_checked_at", "last_error", "created_at"}
LIST_TEXT = """https://www.douyin.com/user/MS4wLjABAAAAexample_FoodUser-000000000000000000000001?from_tab_name=main
https://www.douyin.com/user/MS4wLjABAAAAexample_TripUser-000000000000000000000002?from_tab_name=main&vid=7100000000000000001
"""


async def test_batch_add_all_kinds(make_env):
    env = await make_env()
    s1, s2, s3 = sec(1), sec(2), sec(3)
    env.engine.short_links["AbCd123"] = s2
    env.engine.short_errors["Broken99"] = RequestFailed("短链接请求超时")
    text = "\n".join([
        f"https://www.douyin.com/user/{s1}?from_tab_name=main&vid=7100000000000000001",   # 完整链接带参数
        "7.66 复制打开抖音，看看【某某的作品】 https://v.douyin.com/AbCd123/ a@b.cn 01/02 :7pm",  # 分享文本里的短链接
        f"https://www.douyin.com/user/{s1}",                                               # 本批重复
        "https://www.douyin.com/user/self?from_tab_name=main",                               # 自己的主页
        "随便一行字",
        "https://www.douyin.com/video/7100000000000000001",                                # 作品链接
        "https://v.douyin.com/NotUser/",                                                    # 短链接指向非主页
        "https://v.douyin.com/Broken99/",                                                   # 网络错误
        f"https://www.iesdouyin.com/share/user/{s3}?sec_uid={s3}&from_ssr=1",              # 分享主页链接
        "   ",
    ])
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": text})
    assert r.status_code == 200, r.text
    data = r.json()
    statuses = [x["status"] for x in data["results"]]
    assert statuses == ["added", "added", "exists", "invalid", "invalid", "invalid", "invalid", "error", "added"]
    assert data["added"] == 3
    for x in data["results"]:
        assert set(x) == {"line", "status", "subscription_id", "message"}
        if x["status"] in ("invalid", "error"):
            assert x["subscription_id"] is None and x["message"]
    assert data["results"][2]["subscription_id"] == data["results"][0]["subscription_id"]
    # 完整链接不发请求、不立即下载
    assert await env.db.scalar("SELECT COUNT(*) FROM runs") == 0

    # 已存在
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": f"https://www.douyin.com/user/{s2}"})
    assert r.json()["results"][0]["status"] == "exists" and r.json()["added"] == 0

    # 全部无效也返回 200
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": "abc\nhttps://www.douyin.com/user/self"})
    assert r.status_code == 200 and r.json()["added"] == 0

    r = await env.client.get(f"{API}/subscriptions")
    page = r.json()
    assert page["total"] == 3 and page["page"] == 1 and page["page_size"] == 20
    for s in page["items"]:
        assert set(s) == SUB_KEYS
        assert s["nickname"] is None and s["state"] == "pending" and s["url"].startswith("https://www.douyin.com/user/MS4w")
        assert s["counts"] == {"completed": 0, "pending": 0, "failed": 0}


async def test_batch_add_list_text(make_env):
    """每行一条、带查询参数的主页链接清单能添加。"""
    env = await make_env()
    text = LIST_TEXT
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": text})
    assert r.status_code == 200
    assert [x["status"] for x in r.json()["results"]] == ["added", "added"]
    secs = {s["sec_user_id"] for s in (await env.client.get(f"{API}/subscriptions")).json()["items"]}
    assert secs == {
        "MS4wLjABAAAAexample_FoodUser-000000000000000000000001",
        "MS4wLjABAAAAexample_TripUser-000000000000000000000002",
    }


async def test_batch_add_empty_and_too_many(make_env):
    env = await make_env()
    for text in ("", "  \n \n\t"):
        r = await env.client.post(f"{API}/subscriptions/batch", json={"text": text})
        assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
        assert "text" in r.json()["error"]["fields"]
    lines = [f"https://www.douyin.com/user/{sec(i)}" for i in range(51)]
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": "\n".join(lines)})
    assert r.status_code == 422 and "text" in r.json()["error"]["fields"]
    r = await env.client.post(f"{API}/subscriptions/batch", json={"text": "\n".join(lines[:50] + ["", ""])})
    assert r.status_code == 200 and r.json()["added"] == 50


async def test_subscription_crud(make_env):
    env = await make_env()
    [sid] = await env.add_subs(sec(1))
    r = await env.client.patch(f"{API}/subscriptions/{sid}", json={"remark": " 美食 ", "enabled": False})
    assert r.status_code == 200 and r.json()["remark"] == "美食" and r.json()["enabled"] is False
    r = await env.client.get(f"{API}/subscriptions", params={"q": "美食"})
    assert r.json()["total"] == 1
    r = await env.client.get(f"{API}/subscriptions", params={"enabled": "true"})
    assert r.json()["total"] == 0
    r = await env.client.get(f"{API}/subscriptions", params={"sort": "nickname", "order": "asc"})
    assert r.status_code == 200
    r = await env.client.get(f"{API}/subscriptions", params={"sort": "bad"})
    assert r.status_code == 422 and "sort" in r.json()["error"]["fields"]
    r = await env.client.get(f"{API}/subscriptions", params={"page_size": 101})
    assert r.status_code == 422 and "page_size" in r.json()["error"]["fields"]
    r = await env.client.get(f"{API}/subscriptions/options")
    assert r.json() == [{"id": sid, "nickname": None, "remark": "美食"}]
    assert (await env.client.get(f"{API}/subscriptions/{sid}/avatar")).status_code == 404
    assert (await env.client.get(f"{API}/subscriptions/999")).json()["error"]["code"] == "not_found"
    assert (await env.client.delete(f"{API}/subscriptions/{sid}")).status_code == 204
    assert (await env.client.get(f"{API}/subscriptions/{sid}")).status_code == 404
