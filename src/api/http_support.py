"""HTTP 通用行为：请求号透传、访问日志与统一异常响应。"""

from __future__ import annotations

import re
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from src.infra.exceptions import AppError, ErrorCode
from src.infra.logging import get_logger, get_request_id, reset_request_id, set_request_id

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
logger = get_logger(__name__)


def configure_http(app: FastAPI) -> None:
    """注册请求上下文中间件与全局异常处理器。"""

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        incoming = request.headers.get("X-Request-Id", "").strip()
        request_id = incoming if _REQUEST_ID_PATTERN.match(incoming) else uuid4().hex
        token = set_request_id(request_id)
        started = perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            reset_request_id(token)
        response.headers["X-Request-Id"] = request_id
        logger.info(
            "%s %s -> %s %.1fms",
            request.method,
            request.url.path,
            response.status_code,
            (perf_counter() - started) * 1000,
        )
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        del request
        # 只返回 public_message，内部 message 仅用于日志排查。
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "code": exc.code.value,
                "message": exc.public_message,
                "request_id": get_request_id(),
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        del request, exc
        return JSONResponse(
            status_code=422,
            content={
                "code": ErrorCode.PARAM_VALIDATION_FAILED.value,
                "message": "请求参数校验失败。",
                "request_id": get_request_id(),
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error path=%s", request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={
                "code": ErrorCode.INTERNAL_ERROR.value,
                "message": "服务内部错误，请稍后再试。",
                "request_id": get_request_id(),
            },
        )