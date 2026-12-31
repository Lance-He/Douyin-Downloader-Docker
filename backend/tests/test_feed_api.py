"""抖音模式 feed 接口测试：认证、仅返回已完成、排序与按博主筛选。"""

from __future__ import annotations

from tests.conftest import blob, sec
from tests.fake_engine import gallery, video

API = "/api/v1"


def aid(n: int) -> str:
    return f"78{n:017d}"


async def test_feed_requires_auth(make_env):
    env = await make_env(login=False)
    r_init = await env.client.get(f"{API}/works/feed")
    assert r_init.status_code == 401
    assert r_init.json()["error"]["code"] == "not_initialized"

    env2 = await make_env()
    await env2.client.post(f"{API}/auth/logout")
    r_unauth = await env2.client.get(f"{API}/works/feed")
    assert r_unauth.status_code == 401
    assert r_unauth.json()["error"]["code"] == "unauthorized"


async def test_feed_empty_when_no_completed(make_env):
    env = await make_env()
    r = await env.client.get(f"{API}/works/feed")
    assert r.status_code == 200
    assert r.json() == {"ids": []}


async def test_feed_returns_only_completed_ordered_and_filterable(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(4096, 1))
    files.add("i.jpeg", b"\xff\xd8\xff" + b"a" * 64, content_type="image/jpeg")

    w1 = video(aid(1), files.url("v.mp4"), title="旧视频", days_ago=5)
    w2 = gallery(aid(2), [files.url("i.jpeg")], title="新图集", days_ago=1)
    w3 = video(aid(3), files.url("v.mp4"), title="同日甲", days_ago=2)
    w4 = video(aid(4), files.url("v.mp4"), title="同日乙", days_ago=2)
    w5 = video(aid(5), files.url("v.mp4"), title="博主二最新", days_ago=0)

    env.engine.add_user(sec(1), "虚构博主一", "2001", [w2, w3, w4, w1])
    env.engine.add_user(sec(2), "虚构博主二", "2002", [w5])
    await env.add_subs(sec(1), sec(2))
    run = await env.run_and_wait()
    assert run["status"] == "completed"

    rows = {n: await env.work(aid(n)) for n in range(1, 6)}
    sub1_id = rows[1]["subscription_id"]
    sub2_id = rows[5]["subscription_id"]

    # 把其中几条改成非 completed 状态，确认不会进入 feed
    await env.db.execute("UPDATE works SET status='failed' WHERE id=?", (rows[1]["id"],))
    await env.db.execute("UPDATE works SET status='pending' WHERE id=?", (rows[3]["id"],))

    r_all = await env.client.get(f"{API}/works/feed")
    assert r_all.status_code == 200
    assert r_all.json()["ids"] == [rows[5]["id"], rows[2]["id"], rows[4]["id"]]

    # 同发布时间按 id 降序：把 w3 恢复 completed，应按 id DESC 排在 w4 相邻位置
    await env.db.execute("UPDATE works SET status='completed' WHERE id=?", (rows[3]["id"],))
    r_tie = await env.client.get(f"{API}/works/feed")
    tie_pair = sorted([rows[3]["id"], rows[4]["id"]], reverse=True)
    assert r_tie.json()["ids"] == [rows[5]["id"], rows[2]["id"], *tie_pair]

    # 按博主筛选
    r_sub1 = await env.client.get(f"{API}/works/feed", params={"subscription_id": sub1_id})
    assert r_sub1.status_code == 200
    assert r_sub1.json()["ids"] == [rows[2]["id"], *tie_pair]

    r_sub2 = await env.client.get(f"{API}/works/feed", params={"subscription_id": sub2_id})
    assert r_sub2.status_code == 200
    assert r_sub2.json()["ids"] == [rows[5]["id"]]

    # 删除作品后不再出现；且 /works/{work_id} 路由未受 /works/feed 影响
    await env.client.post(f"{API}/works/delete", json={"ids": [rows[5]["id"]]})
    r_after_del = await env.client.get(f"{API}/works/feed", params={"subscription_id": sub2_id})
    assert r_after_del.json() == {"ids": []}

    r_detail = await env.client.get(f"{API}/works/{rows[2]['id']}")
    assert r_detail.status_code == 200
    assert r_detail.json()["id"] == rows[2]["id"]
