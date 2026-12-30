"""A11：调度。全部用 FakeClock，不真实等待。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.scheduler import next_run, window_owner
from tests.conftest import blob, sec
from tests.fake_clock import FakeClock
from tests.fake_engine import video

TZ = ZoneInfo("Asia/Shanghai")
API = "/api/v1"
ALL = [1, 2, 3, 4, 5, 6, 7]


def t(y, m, d, hh, mm, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=TZ)


# 2026-12-28 是周一
def test_window_owner_basic():
    assert window_owner(t(2026, 12, 28, 0, 59), "01:00", "06:00", ALL) is None
    assert window_owner(t(2026, 12, 28, 1, 0), "01:00", "06:00", ALL) == date(2026, 12, 28)
    assert window_owner(t(2026, 12, 28, 5, 59, 59), "01:00", "06:00", ALL) == date(2026, 12, 28)
    assert window_owner(t(2026, 12, 28, 6, 0), "01:00", "06:00", ALL) is None
    assert window_owner(t(2026, 12, 28, 3, 0), "01:00", "01:00", ALL) is None  # 相同无效


def test_window_owner_cross_midnight_and_weekday():
    fri = [5]
    # 周五 23:30 → 归属周五；周六 02:00 仍属周五的时段
    assert window_owner(t(2027, 1, 1, 23, 30), "23:00", "06:00", fri) == date(2027, 1, 1)
    assert window_owner(t(2027, 1, 2, 2, 0), "23:00", "06:00", fri) == date(2027, 1, 1)
    # 周六 23:30 不在（周六不在星期里）；周日 02:00 属于周六的时段，也不在
    assert window_owner(t(2027, 1, 2, 23, 30), "23:00", "06:00", fri) is None
    assert window_owner(t(2027, 1, 3, 2, 0), "23:00", "06:00", fri) is None
    # 周五 02:00 属于周四的时段，不在
    assert window_owner(t(2027, 1, 1, 2, 0), "23:00", "06:00", fri) is None


def test_next_run():
    now = t(2026, 12, 28, 7, 0)
    assert next_run(now, "01:00", "06:00", ALL, None) == t(2026, 12, 29, 1, 0)
    assert next_run(t(2026, 12, 28, 0, 30), "01:00", "06:00", ALL, None) == t(2026, 12, 28, 1, 0)
    inside = t(2026, 12, 28, 3, 0)
    assert next_run(inside, "01:00", "06:00", ALL, None) == inside
    assert next_run(inside, "01:00", "06:00", ALL, "2026-12-28") == t(2026, 12, 29, 1, 0)
    assert next_run(now, "01:00", "06:00", [3], None) == t(2026, 12, 30, 1, 0)  # 下一个周三


async def _enable(env, start="01:00", end="06:00", weekdays=None):
    st = (await env.client.get(f"{API}/settings")).json()
    st["schedule"] = {"enabled": True, "window_start": start, "window_end": end, "weekdays": weekdays or ALL}
    r = await env.client.put(f"{API}/settings", json=st)
    assert r.status_code == 200, r.text


async def test_tick_triggers_once_and_restart_no_duplicate(make_env):
    clock = FakeClock(t(2026, 12, 28, 0, 59, 50))
    env = await make_env(clock=clock, start_worker=False, name="s1")
    assert (await env.client.get(f"{API}/settings")).json()["schedule"] == {
        "enabled": False, "window_start": "01:00", "window_end": "06:00", "weekdays": ALL}
    assert await env.ctx.scheduler.tick() is None  # 默认关闭
    await _enable(env)
    assert await env.ctx.scheduler.tick() is None  # 时段外
    d = (await env.client.get(f"{API}/dashboard")).json()
    assert d["schedule"] == {"enabled": True, "next_run_at": "2026-12-28T01:00:00+08:00", "paused_reason": None}
    clock.advance(10)  # 01:00:00
    run_id = await env.ctx.scheduler.tick()
    assert run_id is not None
    row = await env.db.fetchone("SELECT trigger, scope FROM runs WHERE id=?", (run_id,))
    assert row["trigger"] == "schedule" and row["scope"] == "all"
    for _ in range(10):
        clock.advance(20)
        assert await env.ctx.scheduler.tick() is None
    # 模拟重启：同一数据目录新建上下文
    await env.ctx.stop()
    env2 = await make_env(clock=clock, start_worker=False, name="s1", login=False)
    clock.advance(3600)
    assert await env2.ctx.scheduler.tick() is None
    assert await env2.db.scalar("SELECT COUNT(*) FROM runs") == 1
    # 第二天时段开始再触发
    clock.set(t(2026, 12, 29, 1, 0, 5))
    assert await env2.ctx.scheduler.tick() is not None


async def test_start_mid_window_catches_up_and_outside_never(make_env):
    clock = FakeClock(t(2026, 12, 28, 3, 17))
    env = await make_env(clock=clock, start_worker=False)
    await _enable(env)
    assert await env.ctx.scheduler.tick() is not None  # 中途开机补触发
    clock.set(t(2026, 12, 28, 7, 0))
    env2 = await make_env(clock=FakeClock(t(2026, 12, 28, 7, 0)), start_worker=False, name="other")
    await _enable(env2)
    assert await env2.ctx.scheduler.tick() is None  # 时段外不补


async def test_cross_midnight_weekday_owner(make_env):
    clock = FakeClock(t(2027, 1, 2, 2, 0))  # 周六凌晨，属于周五 23:00 开始的时段
    env = await make_env(clock=clock, start_worker=False)
    await _enable(env, "23:00", "06:00", [5])
    assert await env.ctx.scheduler.tick() is not None
    assert await env.db.kv_get("schedule_state") == {"last_window": "2027-01-01"}
    clock.set(t(2027, 1, 2, 23, 30))  # 周六晚不触发
    assert await env.ctx.scheduler.tick() is None


async def test_window_change_and_cookie_restore(make_env):
    clock = FakeClock(t(2026, 12, 28, 7, 30))
    env = await make_env(clock=clock, start_worker=False, cookie=None)
    await env.db.kv_set("schedule_state", {"last_window": "2026-12-27"})
    await _enable(env, "01:00", "06:00")
    assert await env.ctx.scheduler.tick() is None
    await _enable(env, "07:00", "08:00")  # 改时段后正处于新时段，但 Cookie 未设置
    assert await env.ctx.scheduler.tick() is None
    assert (await env.client.get(f"{API}/dashboard")).json()["schedule"]["paused_reason"] == "cookie_missing"
    await env.client.post(f"{API}/cookies", json={"cookie": "sessionid_ss=abcdef123"})
    assert await env.ctx.scheduler.tick() is not None  # Cookie 恢复后触发
    assert await env.db.kv_get("schedule_state") == {"last_window": "2026-12-28"}
    # 同一天再改到另一个时段不会重复触发
    clock.set(t(2026, 12, 28, 9, 30))
    await _enable(env, "09:00", "10:00")
    assert await env.ctx.scheduler.tick() is None


async def test_equal_window_rejected_by_api(make_env):
    env = await make_env(start_worker=False)
    st = (await env.client.get(f"{API}/settings")).json()
    st["schedule"].update(window_start="02:00", window_end="02:00")
    r = await env.client.put(f"{API}/settings", json=st)
    assert r.status_code == 422 and "schedule.window_end" in r.json()["error"]["fields"]
    st["schedule"].update(window_start="02:00", window_end="03:00", weekdays=[])
    r = await env.client.put(f"{API}/settings", json=st)
    assert r.status_code == 422 and "schedule.weekdays" in r.json()["error"]["fields"]
    st["schedule"].update(window_start="25:00", weekdays=[1])
    r = await env.client.put(f"{API}/settings", json=st)
    assert "schedule.window_start" in r.json()["error"]["fields"]
    st["schedule"]["window_start"] = "02:00"
    st["download"] = {"concurrency": 5, "min_free_gb": 0}
    r = await env.client.put(f"{API}/settings", json=st)
    assert {"download.concurrency", "download.min_free_gb"} <= set(r.json()["error"]["fields"])
    st["download"] = {"concurrency": 4, "min_free_gb": 1000}
    r = await env.client.put(f"{API}/settings", json=st)
    assert r.status_code == 200 and r.json()["download"] == {"concurrency": 4, "min_free_gb": 1000, "original_quality": True}


async def test_window_end_does_not_interrupt_run(make_env, files):
    clock = FakeClock(t(2026, 12, 28, 5, 59, 50))
    env = await make_env(clock=clock)
    await env.set_settings(concurrency=1)
    s = sec(1)
    for i in range(3):
        files.add(f"w{i}.mp4", blob(200_000, i), delay=0.03, chunk=32768)
    env.engine.add_user(s, "博主", "1", [video(f"7{i:018d}", files.url(f"w{i}.mp4")) for i in range(3)])
    await env.add_subs(s)
    await _enable(env)
    run_id = await env.ctx.scheduler.tick()
    assert run_id
    clock.set(t(2026, 12, 28, 6, 30))  # 时段已结束
    assert await env.ctx.scheduler.tick() is None
    run = await env.wait_run(run_id)
    assert run["status"] == "completed" and run["works_completed"] == 3
