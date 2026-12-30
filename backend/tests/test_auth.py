"""A1：首次设置、登录、退出、改密码、锁定、未登录 401、Origin 不符 403。"""

from __future__ import annotations

import httpx

from tests.conftest import PASSWORD

API = "/api/v1"


async def test_setup_login_logout_flow(make_env):
    env = await make_env(login=False)
    c = env.client
    r = await c.get(f"{API}/auth/state")
    assert r.json()["initialized"] is False and r.json()["authenticated"] is False
    assert "GPL-3.0" in r.json()["disclaimer"]

    # 未初始化时其他接口 401 not_initialized；health 不需要登录
    assert (await c.get(f"{API}/health")).status_code == 200
    r = await c.get(f"{API}/dashboard")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_initialized"
    r = await c.post(f"{API}/auth/login", json={"password": PASSWORD})
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_initialized"

    # 密码长度、免责声明校验
    r = await c.post(f"{API}/auth/setup", json={"password": "short", "accept_disclaimer": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert "password" in r.json()["error"]["fields"]
    r = await c.post(f"{API}/auth/setup", json={"password": "x" * 129, "accept_disclaimer": True})
    assert r.status_code == 422
    r = await c.post(f"{API}/auth/setup", json={"password": PASSWORD, "accept_disclaimer": False})
    assert r.status_code == 422 and "accept_disclaimer" in r.json()["error"]["fields"]

    r = await c.post(f"{API}/auth/setup", json={"password": PASSWORD, "accept_disclaimer": True})
    assert r.status_code == 204
    sc = r.headers["set-cookie"]
    assert "dy_session=" in sc and "HttpOnly" in sc and "SameSite=strict" in sc.replace("Strict", "strict")
    assert "Path=/" in sc and "Secure" not in sc
    assert (await c.get(f"{API}/auth/state")).json()["authenticated"] is True
    assert (await c.get(f"{API}/dashboard")).status_code == 200

    r = await c.post(f"{API}/auth/setup", json={"password": PASSWORD, "accept_disclaimer": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_initialized"

    # 退出后 401 unauthorized
    assert (await c.post(f"{API}/auth/logout")).status_code == 204
    r = await c.get(f"{API}/dashboard")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"

    r = await c.post(f"{API}/auth/login", json={"password": "wrong-password"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "bad_password"
    r = await c.post(f"{API}/auth/login", json={"password": PASSWORD})
    assert r.status_code == 204
    assert (await c.get(f"{API}/dashboard")).status_code == 200


async def test_session_token_hashed_and_expires(make_env):
    env = await make_env()
    token = env.client.cookies.get("dy_session")
    assert token and len(token) >= 43  # 256 位
    rows = await env.db.fetchall("SELECT token_hash FROM sessions")
    assert rows and all(r["token_hash"] != token for r in rows)
    env.clock.advance(31 * 86400)
    r = await env.client.get(f"{API}/dashboard")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


async def test_change_password_invalidates_other_sessions(make_env):
    env = await make_env()
    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://testserver")
    try:
        assert (await other.post(f"{API}/auth/login", json={"password": PASSWORD})).status_code == 204
        assert (await other.get(f"{API}/dashboard")).status_code == 200
        old_token = env.client.cookies.get("dy_session")

        r = await env.client.post(f"{API}/auth/password", json={"old_password": "nope-nope", "new_password": "new-pass-123"})
        assert r.status_code == 401 and r.json()["error"]["code"] == "bad_password"
        assert (await env.client.get(f"{API}/dashboard")).status_code == 200  # bad_password 不会登出

        r = await env.client.post(f"{API}/auth/password", json={"old_password": PASSWORD, "new_password": "short"})
        assert r.status_code == 422

        r = await env.client.post(f"{API}/auth/password", json={"old_password": PASSWORD, "new_password": "new-pass-123"})
        assert r.status_code == 204
        assert env.client.cookies.get("dy_session") != old_token
        assert (await env.client.get(f"{API}/dashboard")).status_code == 200
        r = await other.get(f"{API}/dashboard")
        assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
        assert (await other.post(f"{API}/auth/login", json={"password": PASSWORD})).status_code == 401
        assert (await other.post(f"{API}/auth/login", json={"password": "new-pass-123"})).status_code == 204
    finally:
        await other.aclose()


async def test_login_lockout_after_5_failures(make_env):
    env = await make_env()
    c = env.client
    await c.post(f"{API}/auth/logout")
    for _ in range(5):
        r = await c.post(f"{API}/auth/login", json={"password": "wrong-password"})
        assert r.status_code == 401
    r = await c.post(f"{API}/auth/login", json={"password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_attempts"
    env.clock.advance(299)
    assert (await c.post(f"{API}/auth/login", json={"password": PASSWORD})).status_code == 429
    env.clock.advance(2)
    assert (await c.post(f"{API}/auth/login", json={"password": PASSWORD})).status_code == 204


async def test_all_protected_endpoints_require_login(make_env):
    env = await make_env()
    await env.client.post(f"{API}/auth/logout")
    c = env.client
    checks = [
        ("GET", "/dashboard"), ("GET", "/cookies"), ("POST", "/cookies"), ("PATCH", "/cookies/1"),
        ("DELETE", "/cookies/1"), ("PUT", "/cookies/order"), ("POST", "/cookies/1/check"),
        ("GET", "/subscriptions/export"), ("POST", "/subscriptions/import/preview"), ("POST", "/subscriptions/import"),
        ("GET", "/settings/next-run"), ("GET", "/subscriptions"), ("GET", "/subscriptions/options"),
        ("POST", "/subscriptions/batch"), ("GET", "/subscriptions/1"), ("PATCH", "/subscriptions/1"),
        ("DELETE", "/subscriptions/1"), ("GET", "/subscriptions/1/avatar"), ("GET", "/runs"), ("POST", "/runs"),
        ("GET", "/runs/1"), ("POST", "/runs/1/cancel"), ("GET", "/runs/1/logs"), ("GET", "/works"),
        ("GET", "/works/1"), ("POST", "/works/delete"), ("POST", "/works/retry"), ("GET", "/works/1/cover"),
        ("GET", "/works/1/files/0"), ("GET", "/settings"), ("PUT", "/settings"), ("POST", "/auth/logout"),
        ("POST", "/auth/password"),
    ]
    for method, path in checks:
        r = await c.request(method, API + path, json={})
        assert r.status_code == 401, (method, path, r.status_code)
        assert r.json()["error"]["code"] == "unauthorized", (method, path)


async def test_origin_mismatch_rejected(make_env):
    env = await make_env()
    c = env.client
    r = await c.post(f"{API}/cookies", json={"cookie": "a=b"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"
    r = await c.post(f"{API}/auth/login", json={"password": PASSWORD}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    r = await c.post(f"{API}/cookies", json={"cookie": "a=bcdefg"}, headers={"Origin": "http://testserver"})
    assert r.status_code == 201
    r = await c.post(f"{API}/cookies", json={"cookie": "a=bcdefgh"})  # 无 Origin 放行
    assert r.status_code == 201
    # GET 不校验 Origin
    r = await c.get(f"{API}/cookies", headers={"Origin": "http://evil.example"})
    assert r.status_code == 200


async def test_unknown_api_path_is_json_404(make_env):
    env = await make_env()
    r = await env.client.get(f"{API}/no-such-thing")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


async def test_docs_disabled_in_production(make_env):
    env = await make_env()
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert (await env.client.get(p)).status_code == 404
