"""文件与文件夹命名：过滤 Windows/Linux 非法字符，单个文件名不超过 200 字节。"""

from __future__ import annotations

import re

MAX_NAME_BYTES = 200
TITLE_CHARS = 50
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")

MIME_EXT = {
    "video/mp4": "mp4",
    "video/quicktime": "mov",
    "video/webm": "webm",
    "video/x-matroska": "mkv",
    "video/x-flv": "flv",
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/heic": "heic",
    "image/heif": "heif",
    "image/avif": "avif",
    "image/bmp": "bmp",
    "audio/mpeg": "mp3",
}

_SIGNATURES: tuple[tuple[int, bytes, str], ...] = (
    (0, b"\xff\xd8\xff", "image/jpeg"),
    (0, b"\x89PNG\r\n\x1a\n", "image/png"),
    (8, b"WEBP", "image/webp"),
    (0, b"GIF8", "image/gif"),
    (4, b"ftypavif", "image/avif"),
    (4, b"ftypheic", "image/heic"),
    (4, b"ftypmif1", "image/heif"),
    (4, b"ftypqt  ", "video/quicktime"),
    (4, b"ftyp", "video/mp4"),
    (0, b"\x1a\x45\xdf\xa3", "video/webm"),
)


def clean(text: str) -> str:
    text = re.sub(r"[\t\r\n]+", " ", text or "")
    text = _ILLEGAL.sub("", text)
    text = _SPACES.sub(" ", text).strip()
    return text.strip(" .")


def _fit_bytes(text: str, limit: int) -> str:
    while text and len(text.encode("utf-8")) > limit:
        text = text[:-1]
    return text.rstrip(" .")


def folder_name(nickname: str | None, uid: str | None, fallback: str) -> str:
    uid_part = clean(uid or "") or fallback
    nick = clean(nickname or "") or "未知博主"
    nick = _fit_bytes(nick, MAX_NAME_BYTES - len(uid_part.encode()) - 1) or "未知博主"
    return f"{nick}_{uid_part}"


def work_file_name(date: str, title: str, aweme_id: str, index: int | None, ext: str) -> str:
    """index 为 None 表示单个视频；图集/实况传 0 起的序号，文件名中显示为 _01。"""
    suffix = f"_{index + 1:02d}" if index is not None else ""
    tail = f"_{aweme_id}{suffix}.{ext}"
    t = clean(title)[:TITLE_CHARS]
    budget = MAX_NAME_BYTES - len(f"{date}_".encode()) - len(tail.encode())
    t = _fit_bytes(t, budget)
    if t:
        return f"{date}_{t}{tail}"
    return f"{date}{tail}"


def mime_from_header(content_type: str | None) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def sniff_mime(head: bytes) -> str | None:
    for offset, sig, mime in _SIGNATURES:
        if head[offset:offset + len(sig)] == sig:
            return mime
    return None


def ext_for(mime: str, kind: str) -> str:
    if mime in MIME_EXT:
        return MIME_EXT[mime]
    return "mp4" if kind == "video" else "jpeg"
