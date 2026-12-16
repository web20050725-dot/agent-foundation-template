"""统一异常体系。

业务代码只抛出 AppError 的子类，由全局异常处理器转换成稳定的 JSON 错误响应，
避免把内部堆栈、SQL、密钥或上游返回正文直接暴露给调用方。
"""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    """对外错误码；前端与调用方按 code 分支处理。"""

    PARAM_VALIDATION_FAILED = "PARAM_VALIDATION_FAILED"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    SERVICE_BUSY = "SERVICE_BUSY"
    SERVICE_NOT_READY = "SERVICE_NOT_READY"
    TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    TOOL_BUDGET_EXCEEDED = "TOOL_BUDGET_EXCEEDED"
    MODEL_ERROR = "MODEL_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """应用异常基类。

    Attributes:
        code: 对外错误码。
        message: 内部诊断信息，只写日志，不直接返回给用户。
        public_message: 可以安全展示给调用方的提示。
        http_status: 非流式接口使用的 HTTP 状态码。
        retryable: 是否属于可重试的临时故障。
    """

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        http_status: int = 500,
        public_message: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.public_message = public_message or message
        self.http_status = http_status
        self.retryable = retryable


class BusinessError(AppError):
    """调用方输入或业务状态不满足要求，重试通常没有意义。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        http_status: int = 400,
        public_message: str | None = None,
    ) -> None:
        super().__init__(code, message, http_status=http_status, public_message=public_message, retryable=False)


class InfrastructureError(AppError):
    """外部依赖或基础设施异常，可能可以重试。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        http_status: int = 503,
        public_message: str | None = None,
        retryable: bool = True,
    ) -> None:
        super().__init__(code, message, http_status=http_status, public_message=public_message, retryable=retryable)


class PolicyDeniedError(BusinessError):
    """当前业务端不允许调用该工具或读取该资源。"""

    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.FORBIDDEN, message, http_status=403, public_message="当前业务端无权使用该能力。")