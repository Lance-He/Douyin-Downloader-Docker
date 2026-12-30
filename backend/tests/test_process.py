"""A12（真实进程）：强制结束进程 / 发送停止信号后重启，任务自动续跑且文件完整。

后端以子进程运行（tests.dev_server --scenario proc），文件由本进程里的假文件服务器提供，
这样服务器能记录续传时的 Range 请求。
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from tests.conftest import blob, sha

BACKEND = Path(__file__).resolve().parents[1]
AID1 = "7600000000000000901"
AID2 = "7600000000000000902"
BIG = 3_000_000


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Proc:
    def __init__(self, root: Path, files_url: str) -> None:
        self.root = root
        self.port = _free_port()
        self.log = open(root / f"server-{self.port}.log", "wb")  # noqa: SIM115
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        self.p = subprocess.Popen(
            [sys.executable, "-m", "tests.dev_server", "--scenario", "proc", "--files-url", files_url,
             "--port", str(self.port), "--data", str(root)],
            cwd=BACKEND, stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        self.c = httpx.Client(base_url=f"http://127.0.0.1:{self.port}/api/v1", timeout=10)
        end = time.time() + 30
        while time.time() < end:
            try:
                if self.c.get("/health").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if self.p.poll() is not None:
                break
            time.sleep(0.2)
        raise AssertionError("子进程后端没有启动：" + (root / f"server-{self.port}.log").read_text("utf-8", "replace"))

    def close(self) -> None:
        self.c.close()
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait(10)
        self.log.close()


def _wait(pred, timeout=30, interval=0.1):  # noqa: ANN001
    end = time.time() + timeout
    while time.time() < end:
        if v := pred():
            return v
        time.sleep(interval)
    raise AssertionError("等待超时")


def _prepare(tmp_path, files):
    data = blob(BIG, 42)
    spec = files.add("p1.mp4", data, delay=0.05, chunk=32 * 1024)
    files.add("p2.mp4", blob(40_000, 43))
    a = Proc(tmp_path, files.base)
    c = a.c
    assert c.post("/auth/setup", json={"password": "proc-pass-1", "accept_disclaimer": True}).status_code == 204
    assert c.post("/cookies", json={"cookie": "sessionid_ss=procsecret1"}).status_code == 201
    r = c.post("/subscriptions/batch", json={"text": "https://www.douyin.com/user/MS4wLjABAAAAprocUser000000000000000000001"})
    assert r.json()["added"] == 1
    s = c.get("/settings").json()
    s["download"]["concurrency"] = 1
    c.put("/settings", json=s)
    run_id = c.post("/runs").json()["id"]
    part = tmp_path / "downloads" / ".tmp" / f"{AID1}_0.part"
    _wait(lambda: part.exists() and part.stat().st_size > 300_000)
    return a, spec, data, run_id, part


def _verify_resume(tmp_path, files, spec, data, run_id, expect_message):  # noqa: ANN001
    spec.delay = 0
    b = Proc(tmp_path, files.base)
    try:
        c = b.c
        assert c.post("/auth/login", json={"password": "proc-pass-1"}).status_code == 204
        old = c.get(f"/runs/{run_id}").json()
        assert old["status"] == "interrupted", old
        assert expect_message in (old["message"] or "")
        resume = c.get("/runs").json()["items"][0]
        assert resume["trigger"] == "resume" and resume["id"] > run_id
        done = _wait(lambda: (d := c.get(f"/runs/{resume['id']}").json())["status"] not in ("queued", "running") and d)
        assert done["status"] == "completed", done
        assert done["works_completed"] == 2
        assert spec.ranges_seen[-1] != "bytes=0-"  # 续传而不是从头下载
        works = {w["aweme_id"]: w for w in c.get("/works").json()["items"]}
        assert works[AID1]["status"] == "completed" and works[AID2]["status"] == "completed"
        detail = c.get(f"/works/{works[AID1]['id']}").json()
        path = tmp_path / "downloads" / "进程测试_900001" / detail["files"][0]["name"]
        assert sha(path.read_bytes()) == sha(data)
        assert not list((tmp_path / "downloads" / ".tmp").glob("*.part"))
    finally:
        b.close()


def test_kill_process_then_resume(tmp_path, files):
    a, spec, data, run_id, part = _prepare(tmp_path, files)
    try:
        a.p.kill()  # Windows 上为 TerminateProcess，相当于 kill -9
        a.p.wait(10)
    finally:
        a.close()
    assert part.exists() and 0 < part.stat().st_size < BIG
    _verify_resume(tmp_path, files, spec, data, run_id, "异常退出")


def test_stop_signal_graceful_then_resume(tmp_path, files):
    a, spec, data, run_id, part = _prepare(tmp_path, files)
    try:
        t0 = time.time()
        if sys.platform == "win32":
            a.p.send_signal(signal.CTRL_BREAK_EVENT)  # uvicorn 在 Windows 上处理 SIGBREAK
        else:
            a.p.send_signal(signal.SIGTERM)
        a.p.wait(15)
        elapsed = time.time() - t0
    finally:
        a.close()
    assert elapsed < 10, elapsed
    log = (tmp_path / f"server-{a.port}.log").read_text("utf-8", "replace")
    assert "Application shutdown complete" in log, log[-2000:]
    _verify_resume(tmp_path, files, spec, data, run_id, "服务停止")

