"""统一错误格式：{error: {code, message, fields?}}。"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .redact import redactor

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields


def error_body(code: str, message: str, fields: dict[str, str] | None = None) -> dict:
    err: dict = {"code": code, "message": message}
    if fields:
        err["fields"] = fields
    return {"error": err}


def error_response(status: int, code: str, message: str, fields: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(error_body(code, message, fields), status_code=status)


def validation(message: str, fields: dict[str, str] | None = None) -> ApiError:
    return ApiError(422, "validation_error", message, fields)


def not_found(message: str = "资源不存在") -> ApiError:
    return ApiError(404, "not_found", message)


_TYPE_MESSAGES = {
    "missing": "必填",
    "int_parsing": "应为整数",
    "int_type": "应为整数",
    "int_from_float": "应为整数",
    "bool_parsing": "应为 true 或 false",
    "bool_type": "应为布尔值",
    "string_type": "应为字符串",
    "list_type": "应为数组",
    "greater_than_equal": "数值过小",
    "less_than_equal": "数值过大",
    "greater_than": "数值过小",
    "less_than": "数值过大",
    "too_short": "数量或长度不足",
    "too_long": "数量或长度超出上限",
    "string_too_short": "长度不足",
    "string_too_long": "长度超出上限",
    "literal_error": "取值无效",
    "enum": "取值无效",
    "json_invalid": "JSON 格式错误",
    "model_type": "格式错误",
    "dict_type": "格式错误",
    "date_from_datetime_parsing": "日期格式应为 YYYY-MM-DD",
    "date_parsing": "日期格式应为 YYYY-MM-DD",
    "date_type": "日期格式应为 YYYY-MM-DD",
    "extra_forbidden": "不支持的字段",
}


def _loc_to_path(loc: tuple) -> str:
    parts = [str(p) for p in loc]
    if parts and parts[0] in ("body", "query", "path", "header", "cookie"):
        parts = parts[1:]
    return ".".join(parts) or "body"


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message, exc.fields)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for e in exc.errors():
            path = _loc_to_path(tuple(e.get("loc", ())))
            ctx = e.get("ctx") if isinstance(e.get("ctx"), dict) else {}
            msg = None
            if e.get("type") == "value_error" and ctx.get("error"):
                msg = str(ctx["error"])
            if not msg:
                msg = _TYPE_MESSAGES.get(e.get("type", ""), "格式不正确")
            fields.setdefault(path, msg)
        return error_response(422, "validation_error", "参数不正确", fields)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return error_response(404, "not_found", "接口不存在")
        if exc.status_code == 405:
            return error_response(405, "not_found", "不支持该请求方法")
        return error_response(exc.status_code, "internal_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def _internal(_: Request, exc: Exception) -> JSONResponse:
        log.error("未处理的异常: %s", redactor.redact(repr(exc)), exc_info=exc)
        return error_response(500, "internal_error", "服务器内部错误")
