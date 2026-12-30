"""脱敏：任何写入日志、任务日志、错误信息的文本都要经过这里。"""

from __future__ import annotations

import logging
import re
import threading

# 常见的抖音登录/风控字段
_SENSITIVE_KEYS = (
    r"sessionid(?:_ss)?|sid_tt|sid_guard|sid_ucp_v1|ssid_ucp_v1|uid_tt(?:_ss)?|"
    r"passport_[A-Za-z0-9_]+|odin_tt|ttwid|msToken|s_v_web_id|UIFID(?:_TEMP)?|uifid|"
    r"__ac_signature|__ac_nonce|a_bogus|X-Bogus|n_mh|sso_uid_tt(?:_ss)?|"
    r"toutiao_sso_user(?:_ss)?|d_ticket|multi_sids|"
    r"csrf_session_id|bd_ticket_guard_client_data|verifyFp|s_fp"
)
_KEY_VALUE = re.compile(rf"(?i)\b({_SENSITIVE_KEYS})(\s*[=:]\s*)([^;&\s'\",}}]+)")
_COOKIE_HEADER = re.compile(r"(?i)(\b(?:set-)?cookie['\"]?\s*[:=]\s*['\"]?)([^'\"\n}]+)")


class Redactor:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._secrets: set[str] = set()

    def add_cookie(self, cookie: str | None) -> None:
        """登记 Cookie 原文及其中较长的值，之后出现在任何文本中都会被替换。"""
        if not cookie:
            return
        items = {cookie.strip()}
        for part in cookie.split(";"):
            if "=" in part:
                value = part.split("=", 1)[1].strip()
                if len(value) >= 6:
                    items.add(value)
        with self._lock:
            self._secrets.update(i for i in items if i)

    def redact(self, text: object) -> str:
        s = str(text)
        with self._lock:
            secrets = sorted(self._secrets, key=len, reverse=True)
        for secret in secrets:
            if secret in s:
                s = s.replace(secret, "***")
        s = _COOKIE_HEADER.sub(lambda m: m.group(1) + "***", s)
        s = _KEY_VALUE.sub(lambda m: f"{m.group(1)}{m.group(2)}***", s)
        return s


redactor = Redactor()


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redactor.redact(super().format(record))


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.handlers[:] = [handler]
    root.setLevel(level)
    # uvicorn 自己的 handler 也换成脱敏格式
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers[:] = []
        lg.propagate = True
    # SQL 参数里可能含 Cookie，调试日志一律关闭
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)
