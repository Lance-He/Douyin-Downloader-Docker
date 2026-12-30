"""用 .baseline/1.0.0/backend 的真实 1.0.0 代码建出一个数据目录，供迁移测试使用。

在子进程中运行，cwd 必须是 .baseline/1.0.0/backend（导入的 app、tests 都是 1.0.0 的）：

    python <本文件> <输出根目录>

输出根目录下生成 data/ 与 downloads/，最后打印一行 ``RESULT {json}``。
不访问网络：FakeEngine + 本地假文件服务器（都是 1.0.0 自带的）。
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path.cwd()))

from app import VERSION  # noqa: E402
from app.config import Config  # noqa: E402
from app.context import AppContext  # noqa: E402
from app.main import build_app  # noqa: E402
from tests.fake_clock import FakeClock  # noqa: E402
from tests.fake_engine import FakeEngine, gallery, video  # noqa: E402
from tests.fake_files import FakeFileServer  # noqa: E402

PASSWORD = "baseline-pass-1"
COOKIE = "sessionid_ss=v100secretcookie; ttwid=1%7Cv100ttwidsecret"
SEC = ["MS4wLjABAAAAv100User00000000000000000001", "MS4wLjABAAAAv100User00000000000000000002",
       "MS4wLjABAAAAv100User00000000000000000003"]
ASSETS = Path.cwd() / "tests" / "assets"


async def wait_idle(ctx: AppContext) -> None:
    for _ in range(3000):
        n = await ctx.db.scalar("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')")
        if not n and not ctx.worker.busy:
            return
        await asyncio.sleep(0.02)
    raise RuntimeError("1.0.0 任务没有结束")


async def main(root: Path) -> dict:
    assert VERSION == "1.0.0", VERSION
    files = FakeFileServer().start()
    va = (ASSETS / "video_a.mp4").read_bytes()
    vb = (ASSETS / "video_b.mp4").read_bytes()
    img = (ASSETS / "image_1.jpeg").read_bytes()
    files.add("va.mp4", va)
    files.add("vb.mp4", vb)
    files.add("img.jpeg", img, content_type="image/jpeg")
    files.add("bad.mp4", b"x", fail_always=404)
    engine = FakeEngine(page_size=10)
    engine.add_user(SEC[0], "旧博主一", "5001", [
        video("7100000000000000001", files.url("va.mp4"), "横竖都有", days_ago=1),
        gallery("7100000000000000002", [files.url("img.jpeg"), files.url("img.jpeg")], "旧图集", days_ago=2),
        video("7100000000000000003", files.url("bad.mp4"), "会失败", days_ago=3),
    ])
    engine.add_user(SEC[1], "旧博主二", "5002", [video("7100000000000000011", files.url("vb.mp4"), "第二次任务")])
    engine.add_user(SEC[2], "停用的博主", "5003", [])
    clock = FakeClock()
    cfg = Config(data_dir=root / "data", download_dir=root / "downloads", tz_name="Asia/Shanghai")
    ctx = AppContext(cfg, engine=engine, clock=clock, start_scheduler=False)
    app = build_app(ctx, manage_lifecycle=False)
    await ctx.start()
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    try:
        api = "/api/v1"
        assert (await c.post(f"{api}/auth/setup", json={"password": PASSWORD, "accept_disclaimer": True})
                ).status_code == 204
        assert (await c.put(f"{api}/cookie", json={"cookie": COOKIE})).status_code == 200
        r = await c.post(f"{api}/subscriptions/batch", json={"text": f"https://www.douyin.com/user/{SEC[0]}"})
        sid1 = r.json()["results"][0]["subscription_id"]
        await c.patch(f"{api}/subscriptions/{sid1}", json={"remark": "=SUM(A1)"})
        # 任务 1：两个作品完成，一个失败
        assert (await c.post(f"{api}/runs")).status_code == 201
        await wait_idle(ctx)
        clock.advance(timedelta(days=1).total_seconds())
        r = await c.post(f"{api}/subscriptions/batch",
                         json={"text": f"https://www.douyin.com/user/{SEC[1]}\nhttps://www.douyin.com/user/{SEC[2]}"})
        sid3 = r.json()["results"][1]["subscription_id"]
        await c.patch(f"{api}/subscriptions/{sid3}", json={"enabled": False})
        # 任务 2：第二个博主
        assert (await c.post(f"{api}/runs")).status_code == 201
        await wait_idle(ctx)
        # 删除一个作品（保留记录），Cookie 检测通过（状态 valid、checked_at 有值）
        w = await ctx.db.fetchone("SELECT id FROM works WHERE aweme_id='7100000000000000002'")
        await c.post(f"{api}/works/delete", json={"ids": [w["id"]]})
        r = await c.post(f"{api}/cookie/check")
        assert r.json()["status"] == "valid", r.text
        s = (await c.get(f"{api}/settings")).json()
        s["schedule"].update(enabled=True, window_start="02:00", window_end="05:30", weekdays=[1, 3, 5])
        s["download"].update(concurrency=2, min_free_gb=20)
        assert (await c.put(f"{api}/settings", json=s)).status_code == 200
        # 一个没有 downloaded_at 落在任何任务内的作品（run_id 回填应为空）
        await ctx.db.execute("UPDATE works SET downloaded_at='2020-01-01T00:00:00+00:00' "
                             "WHERE aweme_id='7100000000000000011'")
        result = {
            "version": VERSION,
            "schema_version": await ctx.db.kv_get("schema_version"),
            "cookie": await ctx.db.kv_get("douyin_cookie"),
            "settings": await ctx.db.kv_get("settings"),
            "subscriptions": [dict(r) for r in await ctx.db.fetchall("SELECT * FROM subscriptions ORDER BY id")],
            "works": [dict(r) for r in await ctx.db.fetchall("SELECT * FROM works ORDER BY id")],
            "work_files": [dict(r) for r in await ctx.db.fetchall("SELECT * FROM work_files ORDER BY work_id, idx")],
            "runs": [dict(r) for r in await ctx.db.fetchall("SELECT * FROM runs ORDER BY id")],
            "run_logs": await ctx.db.scalar("SELECT COUNT(*) FROM run_logs"),
            "sessions": await ctx.db.scalar("SELECT COUNT(*) FROM sessions"),
            "password_hash": await ctx.db.kv_get("password_hash"),
            "file_hits": {k: v.hits for k, v in files.specs.items()},
        }
    finally:
        await c.aclose()
        await ctx.stop()
        files.stop()
    return result


if __name__ == "__main__":
    out = asyncio.run(main(Path(sys.argv[1])))
    print("RESULT " + json.dumps(out, ensure_ascii=False))
