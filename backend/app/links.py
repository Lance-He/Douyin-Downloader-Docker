"""从文本中提取博主主页链接（规则与上游 link.Extractor 一致，另加 MS4w 校验）。"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

_URL = re.compile(r"https?://[^\s\u3000，。、“”\"'<>]+", re.IGNORECASE)
_ACCOUNT = re.compile(r"^https?://(?:www\.)?douyin\.com/user/([A-Za-z0-9_\-.]+)", re.IGNORECASE)
_SHARE = re.compile(r"^https?://(?:www\.)?iesdouyin\.com/share/user/([A-Za-z0-9_\-.]+)", re.IGNORECASE)
_SHORT = re.compile(r"^https?://v\.douyin\.com/[A-Za-z0-9_\-]+/?", re.IGNORECASE)


def find_urls(text: str) -> list[str]:
    return [m.group(0).rstrip(").,;!?）】") for m in _URL.finditer(text or "")]


def find_short_link(text: str) -> str | None:
    for url in find_urls(text):
        if m := _SHORT.match(url):
            return m.group(0)
    return None


def valid_sec_user_id(sec: str | None) -> bool:
    return bool(sec) and sec.startswith("MS4w") and len(sec) >= 20


def extract_sec_user_id(url: str) -> str | None:
    """从完整主页链接或分享链接中取 sec_user_id；不是有效博主链接时返回 None。"""
    for pattern in (_ACCOUNT, _SHARE):
        if m := pattern.match(url or ""):
            sec = m.group(1)
            if valid_sec_user_id(sec):
                return sec
            return None
    # 有些跳转地址把 sec_uid 放在查询参数里
    try:
        q = parse_qs(urlparse(url).query)
    except ValueError:
        return None
    for key in ("sec_uid", "sec_user_id"):
        if (v := q.get(key)) and valid_sec_user_id(v[0]):
            return v[0]
    return None


def classify_line(line: str) -> tuple[str, str | None]:
    """返回 (kind, value)：kind 为 full（value=sec_user_id）、short（value=短链接）或 invalid（value=原因）。"""
    urls = find_urls(line)
    if not urls:
        return "invalid", "没有找到链接"
    for url in urls:
        if _SHORT.match(url):
            return "short", _SHORT.match(url).group(0)  # type: ignore[union-attr]
        if _ACCOUNT.match(url) or _SHARE.match(url):
            sec = extract_sec_user_id(url)
            if sec:
                return "full", sec
            return "invalid", "不是有效的博主主页链接"
    return "invalid", "不支持的链接，请粘贴抖音博主主页链接或分享链接"


def profile_url(sec_user_id: str) -> str:
    return f"https://www.douyin.com/user/{sec_user_id}"
