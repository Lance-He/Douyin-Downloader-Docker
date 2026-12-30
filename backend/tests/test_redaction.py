"""A2：任何接口响应、任务日志、服务日志中都不出现 Cookie 明文。"""

from __future__ import annotations

import logging

from app.engine import RequestFailed
from app.redact import RedactingFormatter, Redactor, redactor
from tests.conftest import COOKIE, blob, sec
from tests.fake_engine import video

API = "/api/v1"
SECRETS = ["abcd1234secretvalue", "secretttwidvalue", "odinsecretvalue123", COOKIE]


def test_redactor_patterns():
    r = Redactor()
    r.add_cookie("sessionid_ss=zzzzsecret999; foo=bar")
    s = r.redact("header Cookie: sessionid_ss=zzzzsecret999; foo=bar and value zzzzsecret999 alone")
    assert "zzzzsecret999" not in s
    s = r.redact("https://x/?msToken=AAAABBBBCCCC&a_bogus=QQQQ&ok=1")
    assert "AAAABBBBCCCC" not in s and "QQQQ" not in s and "ok=1" in s
    s = r.redact("{'Set-Cookie': 'ttwid=1|abc; Path=/'}")
    assert "1|abc" not in s
    s = r.redact("sessionid=deadbeef1234 sid_guard=xyz789")
    assert "deadbeef1234" not in s and "xyz789" not in s


def test_formatter_redacts_service_logs():
    redactor.add_cookie(COOKIE)
    rec = logging.LogRecord("x", logging.INFO, __file__, 1, "got %s", (COOKIE,), None)
    out = RedactingFormatter("%(message)s").format(rec)
    assert all(s not in out for s in SECRETS)


def test_upstream_logger_drops_output_false(caplog, tmp_path):
    from app.config import Config
    from app.engine.douyin import UpstreamDouyinEngine, _UpstreamLogger

    UpstreamDouyinEngine(Config(data_dir=tmp_path / "d", download_dir=tmp_path / "dl"))
    lg = _UpstreamLogger()
    with caplog.at_level(logging.INFO, logger="app.engine"):
        lg.info("Params: msToken=SECRETTOKEN123&X-Bogus=abc", False)
        lg.info("Response Headers: {'set-cookie': 'sessionid=zzz'}", False)
        lg.warning("normal message msToken=LEAK999")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "SECRETTOKEN123" not in text and "sessionid=zzz" not in text
    assert "normal message" in text and "LEAK999" not in text


async def test_no_cookie_in_api_logs_or_service_logs(make_env, files, caplog):
    env = await make_env()
    files.add("v.mp4", blob(1000, 1))
    env.engine.add_user(sec(1), "博主", "1", [])
    env.engine.profile_errors[sec(1)] = RequestFailed(f"请求失败 Cookie: {COOKIE}")
    env.engine.add_user(sec(2), "博主2", "2", [video("7000000000000000002", files.url("v.mp4"))])
    env.engine.page_errors[sec(2)] = {1: RequestFailed(f"oops sessionid_ss=abcd1234secretvalue")}
    await env.add_subs(sec(1), sec(2))
    formatter = RedactingFormatter("%(name)s %(message)s")
    with caplog.at_level(logging.DEBUG):
        run = await env.run_and_wait()
        await env.client.post(f"{API}/cookies/1/check")
    bodies = []
    for path in ("/dashboard", "/cookies", "/subscriptions", "/subscriptions/options", f"/runs/{run['id']}",
                 f"/runs/{run['id']}/logs", "/runs", "/works", "/settings", "/auth/state"):
        r = await env.client.get(API + path)
        assert r.status_code == 200, path
        bodies.append(r.text)
    for t in bodies:
        assert all(s not in t for s in SECRETS), t[:300]
    rows = await env.db.fetchall("SELECT message FROM run_logs")
    assert any("请求失败" in r["message"] for r in rows)
    assert all(s not in r["message"] for r in rows for s in SECRETS)
    logs = "\n".join(formatter.format(r) for r in caplog.records)
    assert all(s not in logs for s in SECRETS)
