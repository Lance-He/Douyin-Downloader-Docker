"""真实上游引擎的不联网冒烟测试（A17 相关）。

在全新的子进程里按生产路径导入上游（create_douyin_engine），构造 Parameter、两次更换 Cookie，
检查：上游工作目录指向 DATA_DIR/engine；上游目录 git status 干净，且连被 .gitignore 忽略的
Volume/ 等也没有新增内容；整个过程中除本机回环地址（上游取 UA 时连 127.0.0.1）外没有任何网络请求。
不访问抖音，不需要真实 Cookie。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
UPSTREAM = BACKEND.parent / "TikTokDownloader"

SCRIPT = r'''
import asyncio, json, sys
from urllib.parse import urlparse

import curl_cffi.requests as cr

seen = []
LOOPBACK = ("127.0.0.1", "localhost", "::1")

def _check(url):
    host = urlparse(str(url)).hostname
    seen.append(host)
    if host not in LOOPBACK:
        raise RuntimeError(f"冒烟测试禁止联网：{url}")

_sync = cr.Session.request
def _sync_guard(self, method, url, *a, **k):
    _check(url)
    return _sync(self, method, url, *a, **k)
cr.Session.request = _sync_guard

_async = cr.AsyncSession.request
async def _async_guard(self, method, url, *a, **k):
    _check(url)
    return await _async(self, method, url, *a, **k)
cr.AsyncSession.request = _async_guard

from app.config import Config
from app.engine import create_douyin_engine

cfg = Config.from_env()
cfg.ensure_dirs()
before_import = "src" in sys.modules
eng = create_douyin_engine(cfg)

async def main():
    await eng.set_cookie("sessionid_ss=smokefirst1111; UIFID=uifid-smoke")
    first = eng.download_headers().get("Cookie", "")
    api = eng._u["API"]
    uifid_first = api.params.get("uifid")
    p1 = eng._param
    await eng.set_cookie("sessionid_ss=smokesecond222")
    second = eng.download_headers().get("Cookie", "")
    p2 = eng._param
    out = {
        "src_preloaded": before_import,
        "volume": str(eng._u["custom"].VOLUME),
        "param_root": str(p2.ROOT),
        "param_cache": str(p2.cache),
        "engine_dir": str(cfg.engine_dir),
        "engine_dir_exists": cfg.engine_dir.is_dir(),
        "first_cookie": first.startswith("sessionid_ss=smokefirst1111"),
        "second_cookie": second.startswith("sessionid_ss=smokesecond222") and "smokefirst" not in second,
        "uifid_first": uifid_first,
        "uifid_after": api.params.get("uifid"),
        "rebuilt": p1 is not p2,
        "douyin_platform": p2.douyin_platform,
        "tiktok_platform": p2.tiktok_platform,
        "max_retry": p2.max_retry,
    }
    await eng.close()
    return out

res = asyncio.run(main())
res["hosts"] = sorted(set(h or "" for h in seen))
print("RESULT " + json.dumps(res, ensure_ascii=False))
'''


def _git_snapshot() -> tuple[str, str]:
    clean = subprocess.run(["git", "status", "--porcelain"], cwd=UPSTREAM, capture_output=True, text=True,
                           check=True).stdout
    full = subprocess.run(["git", "status", "--porcelain", "--ignored", "--untracked-files=all"], cwd=UPSTREAM,
                          capture_output=True, text=True, check=True).stdout
    return clean, full


@pytest.mark.skipif(shutil.which("git") is None, reason="没有 git")
def test_real_upstream_engine_smoke_offline(tmp_path):
    clean_before, full_before = _git_snapshot()
    assert clean_before.strip() == ""
    data_dir = tmp_path / "data"
    env = {**os.environ, "DATA_DIR": str(data_dir), "DOWNLOAD_DIR": str(tmp_path / "downloads"),
           "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("UPSTREAM_DIR", None)
    p = subprocess.run([sys.executable, "-c", SCRIPT], cwd=BACKEND, capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
    line = next(ln for ln in p.stdout.splitlines() if ln.startswith("RESULT "))
    res = json.loads(line[len("RESULT "):])

    engine_dir = (data_dir / "engine").resolve()
    assert res["src_preloaded"] is False
    assert Path(res["volume"]).resolve() == engine_dir and Path(res["engine_dir"]).resolve() == engine_dir
    assert Path(res["param_root"]).resolve() == engine_dir
    assert Path(res["param_cache"]).resolve().parent == engine_dir
    assert res["engine_dir_exists"] is True
    assert not (data_dir / "Cache").exists()  # DATA_DIR 下不能有 Cache（上游会把它移走）
    assert res["first_cookie"] and res["second_cookie"] and res["rebuilt"]
    assert res["uifid_first"] == "uifid-smoke" and res["uifid_after"] == ""
    assert res["douyin_platform"] is True and res["tiktok_platform"] is False and res["max_retry"] == 3
    assert set(res["hosts"]) <= {"127.0.0.1", "localhost", "::1"}, res["hosts"]

    clean_after, full_after = _git_snapshot()
    assert clean_after.strip() == "", clean_after
    assert full_after == full_before  # 被忽略的 Volume/ 等也没有新增文件
