"""接口字段、静态前端与 SPA 回退、A17 上游目录干净、命令行重置密码。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from app.config import Config
from app.context import AppContext
from app.main import build_app
from tests.conftest import blob, sec
from tests.fake_engine import FakeEngine, video

API = "/api/v1"
UPSTREAM = Path(__file__).resolve().parents[2] / "TikTokDownloader"
BACKEND = Path(__file__).resolve().parents[1]


async def test_dashboard_shape(make_env, files):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "博主", "1", [video("7000000000000000001", files.url("v.mp4"))])
    await env.add_subs(sec(1))
    await env.run_and_wait()
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert set(d) == {"cookie", "schedule", "current_run", "last_run", "disk", "counts", "today", "recent_works"}
    assert set(d["schedule"]) == {"enabled", "next_run_at", "paused_reason"}
    assert set(d["disk"]) == {"total", "free", "min_free", "low"}
    assert d["counts"] == {"subscriptions": 1, "works_completed": 1, "works_pending": 0, "works_failed": 0,
                           "size_bytes": 1000}
    assert d["current_run"] is None and d["last_run"]["status"] == "completed"
    assert len(d["recent_works"]) == 1
    r = await env.client.get(f"{API}/works", params={"published_from": "2026-06-01", "published_to": "2026-06-01"})
    assert r.json()["total"] == 1
    r = await env.client.get(f"{API}/works", params={"published_from": "2026-06-02"})
    assert r.json()["total"] == 0
    r = await env.client.get(f"{API}/works", params={"published_from": "2026/06/01"})
    assert r.status_code == 422 and "published_from" in r.json()["error"]["fields"]
    r = await env.client.get(f"{API}/works", params={"q": "视频", "type": "video", "status": "completed",
                                                    "sort": "size_bytes", "order": "asc"})
    assert r.json()["total"] == 1


async def _static_client(tmp_path, static: Path | None):
    cfg = Config(data_dir=tmp_path / "data", download_dir=tmp_path / "dl", static_dir=static)
    ctx = AppContext(cfg, engine=FakeEngine(), start_background=False)
    app = build_app(ctx, manage_lifecycle=False)
    await ctx.start()
    return ctx, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_static_spa_fallback(tmp_path):
    static = tmp_path / "dist"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html>INDEX</html>", "utf-8")
    (static / "assets" / "app.js").write_text("console.log(1)", "utf-8")
    ctx, c = await _static_client(tmp_path, static)
    try:
        assert "INDEX" in (await c.get("/")).text
        assert "INDEX" in (await c.get("/works?status=failed")).text  # SPA 路由回退
        assert "INDEX" in (await c.get("/runs/12")).text
        r = await c.get("/assets/app.js")
        assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
        r = await c.get("/api/v1/unknown")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        r = await c.post("/api/v1/unknown/x")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        r = await c.get("/../data/app.db")
        assert "SQLite" not in r.text
        assert (await c.get("/api/v1/health")).json()["status"] == "ok"
    finally:
        await c.aclose()
        await ctx.stop()


async def test_static_dir_missing_still_starts(tmp_path):
    ctx, c = await _static_client(tmp_path, tmp_path / "not-there")
    try:
        assert (await c.get("/api/v1/health")).status_code == 200
        r = await c.get("/")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    finally:
        await c.aclose()
        await ctx.stop()


def test_cli_reset_password(tmp_path):
    import asyncio

    from app.db import Database

    async def init():
        db = Database(tmp_path / "data" / "app.db")
        await db.open()
        await db.kv_set("password_hash", "x")
        await db.execute("INSERT INTO sessions VALUES('h','a','b')")
        await db.close()

    asyncio.run(init())
    env = {**os.environ, "DATA_DIR": str(tmp_path / "data"), "DOWNLOAD_DIR": str(tmp_path / "dl"),
           "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, "-m", "app.cli", "reset-password", "--password-stdin"], cwd=BACKEND,
                       input="new-password-1\n", capture_output=True, text=True, env=env, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    from app.security import verify_password

    async def check():
        db = Database(tmp_path / "data" / "app.db")
        await db.open()
        h = await db.kv_get("password_hash")
        n = await db.scalar("SELECT COUNT(*) FROM sessions")
        await db.close()
        return h, n

    h, n = asyncio.run(check())
    assert verify_password("new-password-1", h) and n == 0
    p = subprocess.run([sys.executable, "-m", "app.cli", "reset-password", "--password-stdin"], cwd=BACKEND,
                       input="short\n", capture_output=True, text=True, env=env, encoding="utf-8")
    assert p.returncode == 1


def test_only_engine_imports_upstream():
    app_dir = BACKEND / "app"
    offenders = []
    for p in app_dir.rglob("*.py"):
        if p.parent.name == "engine" and p.name == "douyin.py":
            continue
        text = p.read_text("utf-8")
        if "from src" in text or "import src" in text:
            offenders.append(str(p))
    assert offenders == []


@pytest.mark.skipif(shutil.which("git") is None, reason="没有 git")
def test_a17_upstream_git_clean():
    """A17：上游目录 git status 保持干净（全部测试都会导入上游代码）。"""
    out = subprocess.run(["git", "status", "--porcelain"], cwd=UPSTREAM, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "", out.stdout
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=UPSTREAM, capture_output=True, text=True).stdout.strip()
    assert head == "c2028c7fb9d0ba01b047198b5cb01770ad980ab9"
