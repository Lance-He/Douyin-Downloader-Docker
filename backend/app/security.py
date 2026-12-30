"""密码哈希、会话令牌、登录失败锁定。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
SESSION_DAYS = 30
MAX_FAILURES = 5
LOCK_SECONDS = 300


def hash_password(password: str, *, n: int = SCRYPT_N) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P,
                            maxmem=128 * 1024 * 1024, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${n}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r),
                                p=int(p), maxmem=128 * 1024 * 1024, dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def new_token() -> str:
    """256 位随机令牌。"""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class _Entry:
    failures: int = 0
    locked_until: float = 0.0


@dataclass
class LoginLimiter:
    """按 IP 统计失败次数：连续 5 次失败锁定 5 分钟。时间用调用方传入的单调时钟。"""

    entries: dict[str, _Entry] = field(default_factory=dict)

    def locked(self, ip: str, now: float) -> float:
        e = self.entries.get(ip)
        if e and e.locked_until > now:
            return e.locked_until - now
        if e and e.locked_until and e.locked_until <= now:
            self.entries.pop(ip, None)
        return 0.0

    def fail(self, ip: str, now: float) -> None:
        e = self.entries.setdefault(ip, _Entry())
        e.failures += 1
        if e.failures >= MAX_FAILURES:
            e.locked_until = now + LOCK_SECONDS
            e.failures = 0

    def success(self, ip: str) -> None:
        self.entries.pop(ip, None)
