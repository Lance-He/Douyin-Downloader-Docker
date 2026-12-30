"""FastAPI 应用。启动：uvicorn app.main:create_app --factory"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import VERSION
from .api import auth, cookie_settings, runs, subscriptions, works
from .config import Config
from .context import AppContext
from .errors import error_response, install_handlers
from .redact import setup_logging

log = logging.getLogger("app")
API_PREFIX = "/api/v1"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True  # 命令行调用通常不带 Origin
    host = request.headers.get("host", "")
    try:
        netloc = urlparse(origin).netloc
    except ValueError:
        return False
    return bool(netloc) and netloc.lower() == host.lower()


def build_app(ctx: AppContext, *, manage_lifecycle: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if manage_lifecycle:
            await ctx.start()
        try:
            yield
        finally:
            if manage_lifecycle:
                await ctx.stop()

    dev = ctx.config.dev
    app = FastAPI(
        title="抖音订阅下载器",
        version=VERSION,
        lifespan=lifespan,
        docs_url="/docs" if dev else None,
        redoc_url="/redoc" if dev else None,
        openapi_url="/openapi.json" if dev else None,
    )
    app.state.ctx = ctx
    install_handlers(app)

    @app.middleware("http")
    async def origin_guard(request: Request, call_next):  # noqa: ANN001, ANN202
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/") and not _origin_ok(request):
            return error_response(403, "bad_origin", "请求来源与当前地址不一致")
        return await call_next(request)

    for module in (auth, cookie_settings, subscriptions, works, runs):
        app.include_router(module.router, prefix=API_PREFIX)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
                   include_in_schema=False)
    async def api_not_found(rest: str) -> JSONResponse:
        return error_response(404, "not_found", "接口不存在")

    static_dir = ctx.config.static_dir
    if static_dir is not None:
        root = static_dir.resolve()

        @app.get("/{path:path}", include_in_schema=False, response_model=None)
        async def spa(path: str) -> Response:
            if root.is_dir():
                candidate = (root / path).resolve()
                if path and candidate.is_relative_to(root) and candidate.is_file():
                    cache = ("public, max-age=31536000, immutable" if path.startswith("assets/")
                             else "no-cache")
                    return FileResponse(candidate, headers={"Cache-Control": cache})
                index = root / "index.html"
                if index.is_file():
                    return FileResponse(index, headers={"Cache-Control": "no-cache"})
            return error_response(404, "not_found", "前端页面不存在")

    return app


def create_app() -> FastAPI:
    setup_logging()
    config = Config.from_env()
    if config.static_dir is not None and not Path(config.static_dir).is_dir():
        log.warning("STATIC_DIR=%s 不存在，只提供 API", config.static_dir)
    return build_app(AppContext(config))
