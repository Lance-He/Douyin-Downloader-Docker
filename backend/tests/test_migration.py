"""F1：用真正由 1.0.0 代码建出的数据库测试升级到 schema 2。

数据库由 tests/build_v100_db.py 在子进程中用 .baseline/1.0.0/backend 的代码生成（整个模块只建一次，每个测试复制一份）。
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app import db as dbmod
from app.db import Database, MigrationError
from tests.fake_engine import video

API = "/api/v1"
BACKEND = Path(__file__).resolve().parents[1]
BASELINE = BACKEND.parent / ".baseline" / "1.0.0" / "backend"
V100_COOKIE = "sessionid_ss=v100secretcookie; ttwid=1%7Cv100ttwidsecret"


@pytest.fixture(scope="module")
def v100(tmp_path_factory):
    if not BASELINE.is_dir():
        pytest.skip("没有 .baseline/1.0.0/backend")
    root = tmp_path_factory.mktemp("v100")
    p = subprocess.run([sys.executable, "-B", str(BACKEND / "tests" / "build_v100_db.py"), str(root)], cwd=BASELINE,
                       capture_output=True, text=True, encoding="utf-8", timeout=300,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-3000:]
    line = next(ln for ln in p.stdout.splitlines() if ln.startswith("RESULT "))
    info = json.loads(line[len("RESULT "):])
    assert info["version"] == "1.0.0" and info["schema_version"] == 1
    return root, info


def _copy(v100, dst: Path) -> Path:
    root, _ = v100
    shutil.copytree(root, dst)
    return dst


def _raw(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _cols(c: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}


async def test_upgrade_keeps_everything(v100, tmp_path, make_env, files):
    root, info = v100
    _copy(v100, tmp_path / "up")
    env = await make_env(name="up", login=False)
    db = env.db
    assert db.migrated_from == 1
    assert await db.kv_get("schema_version") == 2
    # 账号：旧密码可登录，旧会话仍在
    r = await env.client.post(f"{API}/auth/login", json={"password": "baseline-pass-1"})
    assert r.status_code == 204
    assert await db.kv_get("password_hash") == info["password_hash"]
    # 订阅、作品、文件、任务、设置
    subs = [dict(r) for r in await db.fetchall("SELECT * FROM subscriptions ORDER BY id")]
    assert subs == info["subscriptions"]
    works = [dict(r) for r in await db.fetchall("SELECT * FROM works ORDER BY id")]
    assert [{k: v for k, v in w.items() if k != "run_id"} for w in works] == info["works"]
    files_rows = [dict(r) for r in await db.fetchall("SELECT * FROM work_files ORDER BY work_id, idx")]
    old_cols = {"work_id", "idx", "rel_path", "mime", "size_bytes"}
    assert [{k: v for k, v in f.items() if k in old_cols} for f in files_rows] == info["work_files"]
    assert all(f["width"] is None and f["height"] is None and f["codec"] is None and f["source"] is None
               and f["probed"] == 0 for f in files_rows)
    runs = [dict(r) for r in await db.fetchall("SELECT * FROM runs ORDER BY id")]
    assert runs == info["runs"]
    assert await db.scalar("SELECT COUNT(*) FROM run_logs") >= info["run_logs"]
    settings = (await env.client.get(f"{API}/settings")).json()
    assert settings["schedule"] == info["settings"]["schedule"]
    assert settings["download"] == {**info["settings"]["download"], "original_quality": True}
    # Cookie：迁为第一条“默认 Cookie”，保留状态和时间；kv 已删除
    assert await db.kv_get("douyin_cookie") is None
    rows = await db.fetchall("SELECT * FROM cookies")
    assert len(rows) == 1
    c = rows[0]
    old = info["cookie"]
    assert (c["name"], c["value"], c["enabled"], c["position"], c["status"], c["message"], c["updated_at"],
            c["checked_at"], c["cooldown_until"]) == ("默认 Cookie", V100_COOKIE, 1, 1, "valid", old["message"],
                                                     old["updated_at"], old["checked_at"], None)
    lst = (await env.client.get(f"{API}/cookies")).json()
    assert lst["items"][0]["active"] is True and lst["items"][0]["status"] == "valid"
    assert "v100secret" not in json.dumps(lst)
    # run_id 回填：按 downloaded_at 落在哪个任务的起止时间内
    by_aweme = {w["aweme_id"]: w for w in works}
    r1, r2 = runs[0], runs[1]
    assert by_aweme["7100000000000000001"]["run_id"] == r1["id"]
    assert by_aweme["7100000000000000002"]["run_id"] == r1["id"]  # 已删除的也回填，不影响筛选（筛选不含 deleted）
    assert by_aweme["7100000000000000003"]["run_id"] is None  # 失败的没有 downloaded_at
    assert by_aweme["7100000000000000011"]["run_id"] is None  # downloaded_at 不在任何任务内
    r = await env.client.get(f"{API}/works", params={"run_id": r1["id"]})
    assert [w["aweme_id"] for w in r.json()["items"]] == ["7100000000000000001"]
    # 备份：VACUUM INTO，只有一份，是迁移前的 v1 库
    backups = list((tmp_path / "up" / "data" / "backup").glob("*.db"))
    assert len(backups) == 1 and backups[0] == db.backup_path and backups[0].name.startswith("app-v1-")
    if os.name == "posix":
        assert (backups[0].stat().st_mode & 0o777) == 0o600
    with _raw(backups[0]) as b:
        assert json.loads(b.execute("SELECT value FROM kv WHERE key='schema_version'").fetchone()[0]) == 1
        assert json.loads(b.execute("SELECT value FROM kv WHERE key='douyin_cookie'").fetchone()[0])["value"] \
            == V100_COOKIE
        assert b.execute("SELECT COUNT(*) FROM works").fetchone()[0] == len(info["works"])
    # 旧文件：第一次查看详情时补读宽高编码并保存
    wid = by_aweme["7100000000000000001"]["id"]
    d = (await env.client.get(f"{API}/works/{wid}")).json()
    assert (d["files"][0]["width"], d["files"][0]["height"], d["files"][0]["codec"], d["files"][0]["source"]) == \
        (360, 640, "h264", None)
    row = await db.fetchone("SELECT width, height, codec, probed FROM work_files WHERE work_id=?", (wid,))
    assert (row["width"], row["height"], row["codec"], row["probed"]) == (360, 640, "h264", 1)
    # 升级后继续使用：已完成的不重复下载（用 1.0.0 的 Cookie 跑一次）
    env.engine.add_user("MS4wLjABAAAAv100User00000000000000000001", "旧博主一", "5001", [
        video("7100000000000000001", files.url("never.mp4"), uri="u1"),
    ])
    env.engine.original_base = files.base
    r = await env.client.post(f"{API}/runs", json={"subscription_ids": [1]})
    run = await env.wait_run(r.json()["id"])
    assert run["status"] == "completed" and run["works_found"] == 0
    assert "never.mp4" not in files.specs and not any(k.startswith("orig-") for k in files.specs)
    assert env.engine.cookie == V100_COOKIE


async def test_restart_does_not_migrate_again(v100, tmp_path):
    root = _copy(v100, tmp_path / "r")
    d = Database(root / "data" / "app.db")
    await d.open()
    first = d.backup_path
    await d.close()
    mtime = first.stat().st_mtime_ns
    d2 = Database(root / "data" / "app.db")
    await d2.open()
    try:
        assert d2.migrated_from is None and d2.backup_path is None
        assert await d2.kv_get("schema_version") == 2
        assert await d2.scalar("SELECT COUNT(*) FROM cookies") == 1
    finally:
        await d2.close()
    assert list((root / "data" / "backup").glob("*.db")) == [first] and first.stat().st_mtime_ns == mtime


async def test_new_database_has_no_backup(tmp_path):
    d = Database(tmp_path / "data" / "app.db")
    await d.open()
    try:
        assert d.migrated_from is None and await d.kv_get("schema_version") == 2
        assert not (tmp_path / "data" / "backup").exists()
    finally:
        await d.close()


async def test_migration_failure_rolls_back(v100, tmp_path, monkeypatch):
    """迁移中途出错：回滚，数据保持 1.0.0 原样，能用 1.0.0 的结构继续读；修复后再启动可正常升级。"""
    root = _copy(v100, tmp_path / "f")
    path = root / "data" / "app.db"
    real = dbmod.PY_MIGRATIONS["python:v2"]

    async def broken(tx):  # noqa: ANN001
        await real(tx)  # 表、列、Cookie 都已改动之后才失败
        raise RuntimeError("模拟迁移中途失败")

    monkeypatch.setitem(dbmod.PY_MIGRATIONS, "python:v2", broken)
    d = Database(path)
    with pytest.raises(MigrationError) as ei:
        await d.open()
    assert "已回滚" in str(ei.value) and "模拟迁移中途失败" in str(ei.value)
    assert d.conn is None
    with _raw(path) as c:
        assert json.loads(c.execute("SELECT value FROM kv WHERE key='schema_version'").fetchone()[0]) == 1
        assert json.loads(c.execute("SELECT value FROM kv WHERE key='douyin_cookie'").fetchone()[0])["value"] \
            == V100_COOKIE
        assert c.execute("SELECT name FROM sqlite_master WHERE name='cookies'").fetchone() is None
        assert "run_id" not in _cols(c, "works") and "width" not in _cols(c, "work_files")
    monkeypatch.setitem(dbmod.PY_MIGRATIONS, "python:v2", real)
    d = Database(path)
    await d.open()
    try:
        assert await d.kv_get("schema_version") == 2 and await d.scalar("SELECT COUNT(*) FROM cookies") == 1
        # 失败时的备份已被这次的备份替换，只留最近一份
        assert len(list((root / "data" / "backup").glob("*.db"))) == 1
    finally:
        await d.close()


async def test_backup_failure_aborts_startup(v100, tmp_path, make_env):
    """备份失败：中止启动并给出中文原因，数据库不改动。"""
    root = _copy(v100, tmp_path / "b")
    (root / "data" / "backup").write_text("不是目录", "utf-8")  # 让建目录失败
    d = Database(root / "data" / "app.db")
    with pytest.raises(MigrationError) as ei:
        await d.open()
    assert "备份失败" in str(ei.value) and "已停止启动" in str(ei.value)
    with _raw(root / "data" / "app.db") as c:
        assert json.loads(c.execute("SELECT value FROM kv WHERE key='schema_version'").fetchone()[0]) == 1
    # 通过 AppContext 启动同样失败
    with pytest.raises(MigrationError):
        await make_env(name="b", login=False)


async def test_only_latest_backup_kept(v100, tmp_path):
    root = _copy(v100, tmp_path / "k")
    bdir = root / "data" / "backup"
    bdir.mkdir()
    (bdir / "app-v1-20200101T000000Z.db").write_bytes(b"old")
    (bdir / "app-v1-x.db.partial").write_bytes(b"partial")
    d = Database(root / "data" / "app.db")
    await d.open()
    await d.close()
    assert sorted(p.name for p in bdir.iterdir()) == [d.backup_path.name]


async def test_newer_schema_refused(tmp_path):
    d = Database(tmp_path / "app.db")
    await d.open()
    await d.kv_set("schema_version", 99)
    await d.close()
    with pytest.raises(MigrationError) as ei:
        await Database(tmp_path / "app.db").open()
    assert "不能降级" in str(ei.value)


async def test_cookie_migration_edge_cases(tmp_path):
    """kv 里的 Cookie 无效（空值、坏 JSON、未知状态）时不会导致迁移失败。"""
    for i, value in enumerate(['{"value": ""}', "not json", '{"value": "a=bcdefg", "status": "weird"}']):
        path = tmp_path / f"e{i}" / "app.db"
        path.parent.mkdir()
        with _raw(path) as c:
            c.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        d = Database(path)
        # 先建到 v1 再塞入数据
        monkey = dbmod.MIGRATIONS
        dbmod.MIGRATIONS = monkey[:1]
        try:
            await d.open()
            await d.execute("INSERT INTO kv VALUES('douyin_cookie', ?)", (value,))
            await d.close()
        finally:
            dbmod.MIGRATIONS = monkey
        d = Database(path)
        await d.open()
        try:
            rows = await d.fetchall("SELECT * FROM cookies")
            assert await d.kv_get("douyin_cookie") is None
            if i == 2:
                assert len(rows) == 1 and rows[0]["status"] == "unverified"
            else:
                assert rows == []
        finally:
            await d.close()
