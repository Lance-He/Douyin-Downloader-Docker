"""抖音 Cookie（可保存多个）：只写不读，接口只返回状态与掩码。

选择规则见 05 第 3.2 节，由纯函数 ``pick_cookie`` 决定，任务和接口共用。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Iterable

from .errors import ApiError, not_found, validation
from .redact import redactor
from .timeutil import from_db, out, to_db

if TYPE_CHECKING:
    from .context import AppContext

LOGIN_KEY = "sessionid_ss"
_PAIR = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+=([^;\s][^;]*)")
MAX_LEN = 32 * 1024
MAX_COOKIES = 10
NAME_MAX = 30


def normalize(raw: str) -> str | None:
    """规整用户粘贴的 Cookie；格式不对返回 None。"""
    s = (raw or "").strip()
    if s.lower().startswith("cookie:"):
        s = s[7:].strip()
    s = re.sub(r"[\r\n\t]+", " ", s).strip()
    if not s or len(s) > MAX_LEN:
        return None
    try:
        s.encode("latin-1")  # HTTP 头只能是 latin-1
    except UnicodeEncodeError:
        return None
    if not _PAIR.search(s):
        return None
    return s


def to_dict(cookie: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in cookie.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                result[k.strip()] = v.strip()
    return result


def mask(cookie: str) -> str:
    d = to_dict(cookie)
    if d.get(LOGIN_KEY):
        key, value = LOGIN_KEY, d[LOGIN_KEY]
    elif d:
        key, value = next(iter(d.items()))
    else:
        return "****"
    return f"{key}={value[:4]}****"


@dataclass
class CookieRow:
    id: int
    name: str
    value: str
    enabled: bool
    position: int
    status: str
    message: str | None
    cooldown_until: datetime | None
    updated_at: str
    checked_at: str | None
    last_used_at: str | None

    def cooling(self, now: datetime) -> bool:
        return self.cooldown_until is not None and self.cooldown_until > now


def _row(r: Any) -> CookieRow:
    return CookieRow(
        id=r["id"], name=r["name"], value=r["value"], enabled=bool(r["enabled"]), position=r["position"],
        status=r["status"], message=r["message"], cooldown_until=from_db(r["cooldown_until"]),
        updated_at=r["updated_at"], checked_at=r["checked_at"], last_used_at=r["last_used_at"],
    )


def pick_cookie(rows: Iterable[CookieRow], now: datetime, *, exclude: Iterable[int] = (),
                allow_invalid: bool = False, require_uncooled: bool = False) -> CookieRow | None:
    """选一个 Cookie。

    已启用且不是 invalid 的：未冷却的优先，按 position；都在冷却时选最早结束冷却的。
    allow_invalid：没有可选的时，用排在最前的已启用 Cookie（手动、重试任务沿用 1.0.0 规则）。
    require_uncooled：只选未冷却的（临时限制后的切换）。
    """
    ex = set(exclude)
    enabled = sorted((r for r in rows if r.enabled and r.id not in ex), key=lambda r: (r.position, r.id))
    ok = [r for r in enabled if r.status != "invalid"]
    fresh = [r for r in ok if not r.cooling(now)]
    if fresh:
        return fresh[0]
    if not require_uncooled and ok:
        return min(ok, key=lambda r: (r.cooldown_until, r.position, r.id))
    if allow_invalid and not require_uncooled and enabled:
        return enabled[0]
    return None


class CookieService:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx

    # 读取 ----------------------------------------------------------------
    async def rows(self) -> list[CookieRow]:
        rs = await self.ctx.db.fetchall("SELECT * FROM cookies ORDER BY position, id")
        return [_row(r) for r in rs]

    async def get(self, cookie_id: int) -> CookieRow | None:
        r = await self.ctx.db.fetchone("SELECT * FROM cookies WHERE id=?", (cookie_id,))
        return _row(r) if r else None

    async def has_enabled(self) -> bool:
        return bool(await self.ctx.db.scalar("SELECT COUNT(*) FROM cookies WHERE enabled=1"))

    async def register_secret(self) -> None:
        for r in await self.rows():
            redactor.add_cookie(r.value)

    def _in_use(self) -> tuple[int | None, str | None]:
        """当前任务正在使用的 (id, 值)；没有任务时为 (None, None)。"""
        worker = self.ctx.worker
        st = getattr(worker, "state", None) if worker else None
        if worker and worker.busy and st is not None and st.cookie_id is not None:
            return st.cookie_id, st.cookie
        return None, None

    async def active_id(self, rows: list[CookieRow] | None = None) -> int | None:
        rows = rows if rows is not None else await self.rows()
        used_id, _ = self._in_use()
        if used_id is not None:
            return used_id if any(r.id == used_id for r in rows) else None
        pick = pick_cookie(rows, self.ctx.clock.now(), allow_invalid=True)
        return pick.id if pick else None

    async def pending_apply(self, rows: list[CookieRow] | None = None) -> bool:
        used_id, used_value = self._in_use()
        if used_id is None:
            return False
        rows = rows if rows is not None else await self.rows()
        cur = next((r for r in rows if r.id == used_id), None)
        return cur is None or not cur.enabled or cur.value != used_value

    def item(self, r: CookieRow, active: int | None) -> dict:
        tz = self.ctx.config.tz
        now = self.ctx.clock.now()
        return {
            "id": r.id,
            "name": r.name,
            "enabled": r.enabled,
            "status": r.status,
            "active": r.id == active,
            "logged_in": bool(to_dict(r.value).get(LOGIN_KEY)),
            "masked": mask(r.value),
            "cooldown_until": out(r.cooldown_until, tz) if r.cooling(now) else None,
            "updated_at": out(r.updated_at, tz),
            "checked_at": out(r.checked_at, tz),
            "last_used_at": out(r.last_used_at, tz),
            "message": r.message,
        }

    async def list_api(self) -> dict:
        rows = await self.rows()
        active = await self.active_id(rows)
        return {"items": [self.item(r, active) for r in rows], "pending_apply": await self.pending_apply(rows)}

    async def item_api(self, cookie_id: int) -> dict:
        rows = await self.rows()
        r = next((x for x in rows if x.id == cookie_id), None)
        if r is None:
            raise not_found("Cookie 不存在")
        return self.item(r, await self.active_id(rows))

    async def summary(self) -> dict:
        rows = await self.rows()
        enabled = [r for r in rows if r.enabled]
        invalid = [r for r in enabled if r.status == "invalid"]
        active_id = await self.active_id(rows)
        active = next((r for r in rows if r.id == active_id), None)
        if not enabled:
            status, message = "missing", None
        elif len(invalid) == len(enabled):
            status, message = "invalid", active.message if active else None
        else:
            # 02：invalid 只在已启用的全部失效时出现。正在使用的那个已失效（例如切换前的 60 秒等待里），
            # 但还有可用的：status、message 取接下来会选用的那个；active 仍是正在使用的那个
            basis = active
            if basis is None or basis.status == "invalid":
                basis = pick_cookie(rows, self.ctx.clock.now()) or basis
            status = basis.status if basis else "unverified"
            message = basis.message if basis else None
        return {
            "status": status,
            "total": len(rows),
            "enabled": len(enabled),
            "invalid": len(invalid),
            "active": {"id": active.id, "name": active.name} if active else None,
            "message": message,
        }

    async def status(self) -> str:
        return (await self.summary())["status"]

    # 修改 ----------------------------------------------------------------
    @staticmethod
    def _name(raw: str | None) -> str:
        name = (raw or "").strip()
        if not 1 <= len(name) <= NAME_MAX:
            raise validation(f"名称应为 1–{NAME_MAX} 字", {"name": f"名称应为 1–{NAME_MAX} 字"})
        return name

    @staticmethod
    def _value(raw: str) -> str:
        value = normalize(raw)
        if value is None:
            raise ApiError(422, "invalid_cookie", "Cookie 格式不正确，请从浏览器复制完整的 Cookie",
                           {"cookie": "格式不正确"})
        return value

    async def create(self, name: str | None, raw: str) -> int:
        value = self._value(raw)
        if name is not None:
            name = self._name(name)
        redactor.add_cookie(value)
        now = to_db(self.ctx.clock.now())
        async with self.ctx.db.tx() as tx:
            rows = await tx.fetchall("SELECT id, name, value, position FROM cookies")
            if len(rows) >= MAX_COOKIES:
                raise ApiError(409, "limit_reached", f"最多保存 {MAX_COOKIES} 个 Cookie")
            if any(r["value"] == value for r in rows):
                raise ApiError(409, "cookie_exists", "已有内容相同的 Cookie", {"cookie": "已有内容相同的 Cookie"})
            if name is None:
                names = {r["name"] for r in rows}
                n = len(rows) + 1
                while f"Cookie {n}" in names:
                    n += 1
                name = f"Cookie {n}"
            position = max((r["position"] for r in rows), default=0) + 1
            cid = await tx.execute(
                "INSERT INTO cookies(name, value, enabled, position, status, updated_at, created_at) "
                "VALUES(?, ?, 1, ?, 'unverified', ?, ?)", (name, value, position, now, now))
        self.ctx.scheduler.poke()
        return cid

    async def patch(self, cookie_id: int, *, name: str | None = None, enabled: bool | None = None,
                    raw: str | None = None) -> None:
        if name is not None:
            name = self._name(name)
        value = self._value(raw) if raw is not None else None
        if value is not None:
            redactor.add_cookie(value)
        changed_value = False
        async with self.ctx.db.tx() as tx:
            row = await tx.fetchone("SELECT * FROM cookies WHERE id=?", (cookie_id,))
            if row is None:
                raise not_found("Cookie 不存在")
            if name is not None:
                await tx.execute("UPDATE cookies SET name=? WHERE id=?", (name, cookie_id))
            if enabled is not None:
                await tx.execute("UPDATE cookies SET enabled=? WHERE id=?", (1 if enabled else 0, cookie_id))
            if value is not None and value != row["value"]:
                dup = await tx.fetchone("SELECT id FROM cookies WHERE value=? AND id!=?", (value, cookie_id))
                if dup:
                    raise ApiError(409, "cookie_exists", "已有内容相同的 Cookie", {"cookie": "已有内容相同的 Cookie"})
                await tx.execute(
                    "UPDATE cookies SET value=?, status='unverified', message=NULL, cooldown_until=NULL, "
                    "checked_at=NULL, updated_at=? WHERE id=?", (value, to_db(self.ctx.clock.now()), cookie_id))
                changed_value = True
        if changed_value:
            await self.ctx.db.checkpoint()
        self.ctx.scheduler.poke()

    async def delete(self, cookie_id: int) -> None:
        n = await self.ctx.db.execute_rc("DELETE FROM cookies WHERE id=?", (cookie_id,))
        if not n:
            raise not_found("Cookie 不存在")
        await self.ctx.db.checkpoint()
        self.ctx.scheduler.poke()

    async def reorder(self, ids: list[int]) -> None:
        async with self.ctx.db.tx() as tx:
            existing = {r["id"] for r in await tx.fetchall("SELECT id FROM cookies")}
            if len(ids) != len(set(ids)) or set(ids) != existing:
                raise validation("排序必须恰好包含全部 Cookie", {"ids": "必须恰好包含全部 Cookie 的 id，且不能重复"})
            for pos, cid in enumerate(ids, start=1):
                await tx.execute("UPDATE cookies SET position=? WHERE id=?", (pos, cid))

    # 任务与检测写回 ------------------------------------------------------
    async def set_status(self, cookie_id: int, status: str, message: str | None, *, only_if_value: str,
                         checked: bool = True) -> bool:
        """更新状态。only_if_value：内容已被改过（或已删除）时不写，避免把新内容标为失效。"""
        msg = redactor.redact(message) if message else message
        sets = "status=?, message=?" + (", checked_at=?" if checked else "")
        params: list[Any] = [status, msg]
        if checked:
            params.append(to_db(self.ctx.clock.now()))
        n = await self.ctx.db.execute_rc(f"UPDATE cookies SET {sets} WHERE id=? AND value=?",
                                         (*params, cookie_id, only_if_value))
        return bool(n)

    async def set_cooldown(self, cookie_id: int, until: datetime | None, *, only_if_value: str) -> None:
        await self.ctx.db.execute("UPDATE cookies SET cooldown_until=? WHERE id=? AND value=?",
                                  (to_db(until) if until else None, cookie_id, only_if_value))

    async def mark_used(self, cookie_id: int, *, only_if_value: str) -> None:
        await self.ctx.db.execute("UPDATE cookies SET last_used_at=? WHERE id=? AND value=?",
                                  (to_db(self.ctx.clock.now()), cookie_id, only_if_value))
