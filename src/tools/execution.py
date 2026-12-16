"""工具执行器：统一处理权限、参数校验、超时、重试、同请求缓存与调用预算。

智能体工具循环只需要调用 execute()，不直接碰 Tool.handler，
这样所有边界（超时、异常转回执、预算）集中在一处，便于审计和测试。
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field, replace
from typing import Any

from src.infra.exceptions import AppError, ErrorCode, PolicyDeniedError
from src.infra.logging import get_logger
from src.tools.base import Tool, ToolContext
from src.tools.policy import ToolPolicy
from src.utils.redaction import redact_sensitive

logger = get_logger(__name__)


@dataclass
class RequestExecutionState:
    """单次聊天请求内的工具调用状态（次数、耗时预算、缓存）。"""

    started_monotonic: float = field(default_factory=time.monotonic)
    call_count: int = 0
    cache: dict[str, ToolExecutionRecord] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolExecutionRecord:
    """工具执行回执；既用于审计，也序列化给模型继续推理。"""

    tool_name: str
    arguments: dict[str, Any]
    ok: bool
    content: str = ""
    error_code: str = ""
    error_message: str = ""
    elapsed_ms: float = 0.0
    cached: bool = False
    attempts: int = 0

    def to_payload(self) -> dict[str, Any]:
        """给 SSE 进度事件用的精简摘要，不包含完整内容。"""
        return {
            "tool": self.tool_name,
            "ok": self.ok,
            "cached": self.cached,
            "error_code": self.error_code,
            "elapsed_ms": round(self.elapsed_ms, 2),
        }

    def to_message(self) -> str:
        """给模型看的工具消息：统一 JSON，错误信息脱敏。"""
        if self.ok:
            payload = {"ok": True, "content": self.content, "cached": self.cached}
        else:
            payload = {"ok": False, "error_code": self.error_code, "message": redact_sensitive(self.error_message)}
        return json.dumps(payload, ensure_ascii=False)


class ToolExecutor:
    """统一执行入口。"""

    def __init__(
        self,
        policy: ToolPolicy,
        *,
        timeout_seconds: float = 10.0,
        max_calls_per_request: int = 8,
        max_elapsed_seconds: float = 30.0,
        max_retries: int = 0,
        cache_max_entries: int = 32,
    ) -> None:
        if timeout_seconds <= 0 or max_calls_per_request < 1 or max_elapsed_seconds <= 0:
            raise ValueError("工具超时、调用上限与总时长必须为正数")
        self._policy = policy
        self._timeout_seconds = timeout_seconds
        self._max_calls = max_calls_per_request
        self._max_elapsed = max_elapsed_seconds
        self._max_retries = max(0, max_retries)
        self._cache_max_entries = max(0, cache_max_entries)

    async def execute(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        context: ToolContext,
        state: RequestExecutionState,
    ) -> ToolExecutionRecord:
        started = time.perf_counter()
        try:
            tool = self._policy.get_allowed(tool_name, context.port)
        except PolicyDeniedError as exc:
            return self._failure(tool_name, arguments, ErrorCode.FORBIDDEN, exc.public_message, started, 0)
        except AppError as exc:
            return self._failure(tool_name, arguments, exc.code, exc.public_message, started, 0)

        validation_error = self._validate_arguments(tool, arguments)
        if validation_error is not None:
            return self._failure(
                tool_name, arguments, ErrorCode.PARAM_VALIDATION_FAILED, validation_error, started, 0
            )

        cache_key = self._cache_key(tool_name, arguments)
        if cache_key is not None and cache_key in state.cache:
            cached = state.cache[cache_key]
            return replace(cached, cached=True, elapsed_ms=0.0, attempts=0)

        if state.call_count >= self._max_calls:
            return self._failure(
                tool_name, arguments, ErrorCode.TOOL_BUDGET_EXCEEDED, "本请求工具调用次数已达上限。", started, 0
            )
        if time.monotonic() - state.started_monotonic >= self._max_elapsed:
            return self._failure(
                tool_name, arguments, ErrorCode.TOOL_TIMEOUT, "本请求工具执行已超过总时长上限。", started, 0
            )
        state.call_count += 1

        last_error: tuple[ErrorCode, str, bool] = (ErrorCode.INTERNAL_ERROR, "工具执行失败。", False)
        attempts = 0
        for attempt in range(1, self._max_retries + 2):
            attempts = attempt
            try:
                content = await asyncio.wait_for(tool.handler(arguments, context), timeout=self._timeout_seconds)
                record = ToolExecutionRecord(
                    tool_name=tool_name,
                    arguments=dict(arguments),
                    ok=True,
                    content=content,
                    elapsed_ms=(time.perf_counter() - started) * 1000,
                    attempts=attempts,
                )
                if cache_key is not None and self._cache_max_entries > 0:
                    if len(state.cache) >= self._cache_max_entries:
                        state.cache.pop(next(iter(state.cache)))
                    state.cache[cache_key] = record
                return record
            except TimeoutError:
                last_error = (ErrorCode.TOOL_TIMEOUT, "工具执行超时。", True)
            except AppError as exc:
                last_error = (exc.code, exc.public_message, exc.retryable)
            except Exception:
                # 工具内部未预期异常不能打断整条流，转成结构化失败回执交给模型。
                logger.exception("tool crashed: %s request_id=%s", tool_name, context.request_id)
                last_error = (ErrorCode.INTERNAL_ERROR, "工具内部错误。", False)
            if not last_error[2] or attempt > self._max_retries:
                break
        code, message, _ = last_error
        return self._failure(tool_name, arguments, code, message, started, attempts)

    @staticmethod
    def _validate_arguments(tool: Tool, arguments: dict[str, Any]) -> str | None:
        properties = tool.parameters.get("properties", {})
        required = tool.parameters.get("required", [])
        missing = [name for name in required if name not in arguments]
        if missing:
            return f"缺少必填参数：{', '.join(missing)}"
        if tool.parameters.get("additionalProperties") is False:
            unknown = [name for name in arguments if name not in properties]
            if unknown:
                return f"包含未定义参数：{', '.join(unknown)}"
        return None

    @staticmethod
    def _cache_key(tool_name: str, arguments: dict[str, Any]) -> str | None:
        try:
            return f"{tool_name}:{json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)}"
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _failure(
        tool_name: str,
        arguments: dict[str, Any],
        code: ErrorCode,
        message: str,
        started: float,
        attempts: int,
    ) -> ToolExecutionRecord:
        return ToolExecutionRecord(
            tool_name=tool_name,
            arguments=dict(arguments),
            ok=False,
            error_code=code.value,
            error_message=message,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            attempts=attempts,
        )