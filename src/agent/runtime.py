"""模型运行时：统一的流式事件协议，以及演示实现与 OpenAI 兼容实现。

智能体只依赖 ChatRuntime.stream() 产出的三类事件：
TextDelta（文本增量）、ToolCallsReady（本轮要调用的工具）与 StreamFinished（结束）。
换成其他模型供应商时，只需要再实现一个 ChatRuntime。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from config import Settings
from src.infra.exceptions import ErrorCode, InfrastructureError
from src.infra.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCallsReady:
    calls: tuple[ToolCall, ...]


@dataclass(frozen=True)
class StreamFinished:
    reason: str


LLMEvent = TextDelta | ToolCallsReady | StreamFinished


class ChatRuntime(Protocol):
    """模型运行时协议：异步生成器按顺序产出 LLMEvent。"""

    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AsyncIterator[LLMEvent]: ...

    async def aclose(self) -> None: ...


class DemoRuntime:
    """离线演示模型：不访问网络，用固定规则演示工具调用与流式回答。

    它只用于模板快速体验与单元测试；生产环境配置好 LLM_* 配置后会改用 OpenAICompatRuntime。
    """

    def __init__(self, *, chunk_size: int = 8) -> None:
        self._chunk_size = chunk_size

    async def aclose(self) -> None:
        return None

    async def _emit_text(self, text: str) -> AsyncIterator[TextDelta]:
        for index in range(0, len(text), self._chunk_size):
            yield TextDelta(text[index:index + self._chunk_size])
            await asyncio.sleep(0)

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AsyncIterator[LLMEvent]:
        tool_names = {
            str((item.get("function") or {}).get("name", ""))
            for item in tools
            if isinstance(item, dict)
        }
        last = messages[-1] if messages else {"role": "user", "content": ""}

        # 已经拿到工具回执：把回执整理成最终回答。
        if last.get("role") == "tool":
            text = self._compose_answer(str(last.get("content", "")))
            async for delta in self._emit_text(text):
                yield delta
            yield StreamFinished(reason="stop")
            return

        user_text = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                user_text = str(message.get("content", ""))
                break

        call = self._pick_call(user_text, tool_names)
        if call is not None:
            yield ToolCallsReady(calls=(call,))
            return

        text = (
            f"（演示模式）已收到：{user_text}。"
            "配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 后可接入真实大模型。"
        )
        async for delta in self._emit_text(text):
            yield delta
        yield StreamFinished(reason="stop")

    @staticmethod
    def _pick_call(user_text: str, tool_names: set[str]) -> ToolCall | None:
        if "get_current_time" in tool_names and any(
            keyword in user_text for keyword in ("几点", "现在时间", "当前时间")
        ):
            return ToolCall(id="demo_time", name="get_current_time", arguments={})
        if "admin_stats" in tool_names and any(keyword in user_text for keyword in ("统计", "审计")):
            return ToolCall(id="demo_stats", name="admin_stats", arguments={})
        if "knowledge_search" in tool_names:
            query = user_text.strip()[:500] or "模板介绍"
            return ToolCall(id="demo_kb", name="knowledge_search", arguments={"query": query})
        return None

    @staticmethod
    def _compose_answer(tool_content: str) -> str:
        snippet = tool_content if len(tool_content) <= 800 else tool_content[:800] + "…"
        return (
            "（演示模式）根据工具返回结果整理如下：\n"
            f"{snippet}\n\n"
            "以上内容由本地演示模型生成；配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 后可接入真实大模型。"
        )


class OpenAICompatRuntime:
    """OpenAI Chat Completions 兼容接口的流式实现（支持工具调用分片拼接）。"""

    def __init__(self, settings: Settings, *, http_client: httpx.AsyncClient | None = None) -> None:
        if not settings.llm_enabled:
            raise ValueError("未配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL，无法启用真实模型")
        self._settings = settings
        self._client = http_client or httpx.AsyncClient(timeout=httpx.Timeout(settings.llm_timeout_seconds))
        self._owns_client = http_client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AsyncIterator[LLMEvent]:
        url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"
        payload: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": messages,
            "temperature": self._settings.llm_temperature,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        pending: dict[int, dict[str, str]] = {}
        finish_reason = "stop"
        try:
            async with self._client.stream("POST", url, headers=headers, json=payload) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", errors="replace")[:300]
                    raise InfrastructureError(
                        ErrorCode.MODEL_ERROR,
                        f"模型接口返回 HTTP {response.status_code}: {body}",
                        http_status=502,
                        public_message="模型服务暂时不可用，请稍后再试。",
                        retryable=True,
                    )
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[len("data:"):].strip()
                    if not data:
                        continue
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        logger.warning("忽略无法解析的模型流式分片")
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    if choice.get("finish_reason"):
                        finish_reason = str(choice["finish_reason"])
                    delta = choice.get("delta") or {}
                    content = delta.get("content")
                    if content:
                        yield TextDelta(str(content))
                    for item in delta.get("tool_calls") or []:
                        index = int(item.get("index", 0))
                        slot = pending.setdefault(index, {"id": "", "name": "", "arguments": ""})
                        if item.get("id"):
                            slot["id"] = str(item["id"])
                        function = item.get("function") or {}
                        if function.get("name"):
                            slot["name"] += str(function["name"])
                        if function.get("arguments"):
                            slot["arguments"] += str(function["arguments"])
        except httpx.TimeoutException as exc:
            raise InfrastructureError(
                ErrorCode.MODEL_ERROR,
                "模型接口调用超时。",
                http_status=504,
                public_message="模型响应超时，请稍后再试。",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise InfrastructureError(
                ErrorCode.MODEL_ERROR,
                f"模型接口网络错误：{exc}",
                http_status=502,
                public_message="模型服务暂时不可用，请稍后再试。",
                retryable=True,
            ) from exc

        if pending:
            calls: list[ToolCall] = []
            for index in sorted(pending):
                slot = pending[index]
                raw_arguments = slot["arguments"].strip()
                try:
                    arguments = json.loads(raw_arguments) if raw_arguments else {}
                except json.JSONDecodeError:
                    arguments = {}
                if not isinstance(arguments, dict):
                    arguments = {}
                calls.append(ToolCall(id=slot["id"] or f"call_{index}", name=slot["name"], arguments=arguments))
            yield ToolCallsReady(calls=tuple(calls))
            return
        yield StreamFinished(reason=finish_reason)


def create_runtime(settings: Settings, *, http_client: httpx.AsyncClient | None = None) -> ChatRuntime:
    """配置齐全时使用真实 OpenAI 兼容模型，否则回退到离线演示模型。"""
    if settings.llm_enabled:
        return OpenAICompatRuntime(settings, http_client=http_client)
    return DemoRuntime()