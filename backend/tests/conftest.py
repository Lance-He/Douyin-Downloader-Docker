from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.config import Config
from app.context import AppContext
from app.main import build_app
from tests.fake_clock import FakeClock
from tests.fake_engine import FakeEngine
from tests.fake_files import FakeFileServer

PASSWORD = "correct-horse-1"
COOKIE = "sessionid_ss=abcd1234secretvalue; ttwid=1%7Csecretttwidvalue; odin_tt=odinsecretvalue123"
GIB = 1024**3


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob(n: int, seed: int = 1) -> bytes:
    """确定性的伪随机内容。"""
    out = bytearray()
    x = seed
    while len(out) < n:
        x = hashlib.sha256(x.to_bytes(8, "little") + bytes(out[-32:])).digest()
        out += x
        x = int.from_bytes(x[:8], "little")
    return bytes(out[:n])


@dataclass
class Env:
    ctx: AppContext
    app: Any
    client: httpx.AsyncClient
    engine: FakeEngine
    clock: FakeClock
    files: FakeFileServer
    disk: SimpleNamespace

    @property
    def db(self):  # noqa: ANN201
        return self.ctx.db

    async def run_and_wait(self, body: dict | None = None, timeout: float = 30) -> dict:
        r = await self.client.post("/api/v1/runs", json=body)
        assert r.status_code in (200, 201), r.text
        return await self.wait_run(r.json()["id"], timeout)

    async def wait_run(self, run_id: int, timeout: float = 30) -> dict:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            row = await self.db.fetchone("SELECT status FROM runs WHERE id=?", (run_id,))
            if row and row["status"] not in ("queued", "running"):
                r = await self.client.get(f"/api/v1/runs/{run_id}")
                return r.json()
            await asyncio.sleep(0.02)
        raise AssertionError(f"任务 #{run_id} 超时未结束")

    async def wait_idle(self, timeout: float = 30) -> None:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            n = await self.db.scalar("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')")
            if not n and not self.ctx.worker.busy:
                return
            await asyncio.sleep(0.02)
        raise AssertionError("队列超时未空闲")

    async def add_subs(self, *secs: str) -> list[int]:
        text = "\n".join(f"https://www.douyin.com/user/{s}" for s in secs)
        r = await self.client.post("/api/v1/subscriptions/batch", json={"text": text})
        assert r.status_code == 200, r.text
        return [x["subscription_id"] for x in r.json()["results"]]

    async def work(self, aweme_id: str) -> Any:
        return await self.db.fetchone("SELECT * FROM works WHERE aweme_id=?", (aweme_id,))

    async def set_settings(self, **download: int) -> None:
        r = await self.client.get("/api/v1/settings")
        s = r.json()
        s["download"].update(download)
        r = await self.client.put("/api/v1/settings", json=s)
        assert r.status_code == 200, r.text


@pytest.fixture
def files():
    s = FakeFileServer().start()
    yield s
    s.stop()


def sec(n: int | str) -> str:
    return f"MS4wLjABAAAA{n}".ljust(40, "x")


@pytest.fixture
async def make_env(tmp_path, files):
    created: list[Env] = []

    async def make(engine: FakeEngine | None = None, clock: FakeClock | None = None, *, name: str = "env",
                   start_worker: bool = True, start_scheduler: bool = False, login: bool = True,
                   cookie: str | None = COOKIE, free: int = 500 * GIB) -> Env:
        cfg = Config(data_dir=tmp_path / name / "data", download_dir=tmp_path / name / "downloads",
                     tz_name="Asia/Shanghai")
        disk = SimpleNamespace(total=1000 * GIB, free=free, used=0)
        ctx = AppContext(cfg, engine=engine or FakeEngine(), clock=clock or FakeClock(),
                         disk_usage=lambda _p: disk, start_background=start_worker,
                         start_scheduler=start_scheduler)
        app = build_app(ctx, manage_lifecycle=False)
        await ctx.start()
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        env = Env(ctx, app, client, ctx.engine, ctx.clock, files, disk)  # type: ignore[arg-type]
        created.append(env)
        if login:
            r = await client.post("/api/v1/auth/setup", json={"password": PASSWORD, "accept_disclaimer": True})
            assert r.status_code == 204, r.text
            if cookie:
                r = await client.post("/api/v1/cookies", json={"name": "主 Cookie", "cookie": cookie})
                assert r.status_code == 201, r.text
        return env

    yield make
    for e in created:
        await e.client.aclose()
        await e.ctx.stop()
