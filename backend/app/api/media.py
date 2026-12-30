"""图片响应：带 ETag 和 Cache-Control: no-cache，支持 If-None-Match。"""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import Request, Response
from fastapi.responses import FileResponse

from ..naming import sniff_mime


def _etag(path: Path) -> str:
    st = path.stat()
    return '"' + hashlib.sha1(f"{st.st_mtime_ns}-{st.st_size}".encode()).hexdigest()[:20] + '"'


def image_response(path: Path, request: Request | None = None) -> Response:
    etag = _etag(path)
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if request is not None and etag in (request.headers.get("if-none-match") or ""):
        return Response(status_code=304, headers=headers)
    with open(path, "rb") as f:
        mime = sniff_mime(f.read(32)) or "application/octet-stream"
    resp = FileResponse(path, media_type=mime, headers=headers)
    return resp
