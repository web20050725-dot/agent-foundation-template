"""总控智能体：提示词装配、工具调用循环、子智能体委派与流式事件输出。

它不直接实现具体业务能力，业务能力来自：
- 工具注册表（src/tools）与端口白名单；
- Skill 方法库（src/SKILL）；
- YAML 子智能体配置（src/agent/subagents.yaml）。
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

from config import Settings
from src.agent.ports import port_prompt
from src.agent.runtime import ChatRuntime, StreamFinished, TextDelta, ToolCall, ToolCallsReady
from src.agent.skills import SkillCatalog
from src.agent.subagents import SubagentDef
from src.infra.audit import AuditLog
from src.infra.exceptions import AppError, ErrorCode, InfrastructureError
from src.infra.logging import get_logger
from src.schema.api_schema import PortType
from src.schema.context import RunContext
from src.tools.base import ToolContext
from src.tools.execution import RequestExecutionState, ToolExecutor
from src.tools.policy import ToolPolicy
from src.tools.registry import openai_tool_schemas
from src.utils.redaction import redact_sensitive

logger = get_logger(__name__)

DELEGATE_TOOL_NAME = "delegate_task"
DELEGATE_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": DELEGATE_TOOL_NAME,
        "description": "把一项边界清晰的子任务委派给指定子智能体，并取回它的文字结论。",
        "parameters": {
            "type": "object",
            "properties": {
                "subagent": {"type": "string", "description": "子智能体名称，必须是系统提示词中列出的可用名称。"},
                "task": {"type": "string", "description": "子任务的目标、范围与期望输出。"},
            },
            "required": ["subagent", "task"],
            "additionalProperties": False,
        },
    },
}


@dataclass(frozen=True)
class AgentEvent:
    """智能体对外产生的事件，由聊天流转换为 SSE。"""

    type: str  # delta | tool
    data: dict[str, Any]


class SupervisorAgent:
    """一次聊天请求的智能体执行器。"""

    def __init__(
        self,
        *,
        settings: Settings,
        runtime: ChatRuntime,
        policy: ToolPolicy,
        executor: ToolExecutor,
        prompts: dict[str, str],
        skills: SkillCatalog,
        subagents: Sequence[SubagentDef],
        audit_log: AuditLog,
    ) -> None:
        self._settings = settings
        self._runtime = runtime
        self._policy = policy
        self._executor = executor
        self._prompts = prompts
        self._skills = skills
        self._subagents = tuple(subagents)
        self._audit_log = audit_log

    async def aclose(self) -> None:
        await self._runtime.aclose()

    def _allowed_subagents(self, port: PortType) -> list[SubagentDef]:
        return [agent for agent in self._subagents if port in agent.ports]

    def _build_system_prompt(self, port: PortType) -> str:
        parts = [self._prompts["supervisor_system"].strip(), port_prompt(port, self._prompts).strip()]
        skill_catalog = self._skills.catalog_text(port)
        if skill_catalog:
            parts.append(self._prompts["skill_section_header"].strip() + "\n" + skill_catalog)
        allowed_subagents = self._allowed_subagents(port)
        if allowed_subagents:
            lines = "\n".join(f"- {agent.name}: {agent.description}" for agent in allowed_subagents)
            parts.append(self._prompts["subagent_section_header"].strip() + "\n" + lines)
            parts.append(self._prompts["delegation_instruction"].strip())
        return "\n\n".join(parts)

    def _tool_schemas_for(self, port: PortType) -> list[dict[str, Any]]:
        schemas = openai_tool_schemas(self._policy.allowed_tools(port))
        if self._allowed_subagents(port):
            schemas.append(DELEGATE_TOOL_SCHEMA)
        return schemas

    async def run(
        self,
        *,
        message: str,
        context: RunContext,
        history: Sequence[dict[str, Any]] = (),
    ) -> AsyncIterator[AgentEvent]:
        """执行一次聊天：模型循环 -> 工具 / 子智能体 -> 最终回答。"""
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._build_system_prompt(context.port)},
            *[dict(item) for item in history],
            {"role": "user", "content": message},
        ]
        tool_context = ToolContext(
            request_id=context.request_id,
            thread_id=context.thread_id,
            port=context.port,
            user_id=context.user_id,
        )
        state = RequestExecutionState()
        schemas = self._tool_schemas_for(context.port)
        finished = False
        iterations = 0

        while iterations < self._settings.agent_model_call_limit:
            iterations += 1
            text_parts: list[str] = []
            calls: tuple[ToolCall, ...] = ()
            try:
                async for event in self._runtime.stream(messages, schemas):
                    if isinstance(event, TextDelta):
                        text_parts.append(event.text)
                        yield AgentEvent("delta", {"text": event.text})
                    elif isinstance(event, ToolCallsReady):
                        calls = event.calls
                    elif isinstance(event, StreamFinished):
                        continue
            except AppError:
                raise
            except Exception as exc:
                logger.exception("model call failed request_id=%s", context.request_id)
                raise InfrastructureError(
                    ErrorCode.MODEL_ERROR,
                    f"模型调用异常：{exc}",
                    public_message="模型服务暂时不可用，请稍后再试。",
                    retryable=True,
                ) from exc

            if not calls:
                finished = True
                break

            assistant_text = "".join(text_parts)
            messages.append(
                {
                    "role": "assistant",
                    "content": assistant_text or None,
                    "tool_calls": [self._wire_tool_call(call) for call in calls],
                }
            )
            for call in calls:
                yield AgentEvent("tool", {"name": call.name, "status": "start"})
                if call.name == DELEGATE_TOOL_NAME:
                    ok, tool_message, summary, elapsed_ms = await self._delegate(
                        call,
                        context=context,
                        tool_context=tool_context,
                        state=state,
                    )
                    cached = False
                else:
                    record = await self._executor.execute(
                        tool_name=call.name,
                        arguments=call.arguments,
                        context=tool_context,
                        state=state,
                    )
                    ok = record.ok
                    tool_message = record.to_message()
                    summary = record.content if record.ok else record.error_message
                    elapsed_ms = record.elapsed_ms
                    cached = record.cached
                yield AgentEvent(
                    "tool",
                    {
                        "name": call.name,
                        "status": "end",
                        "ok": ok,
                        "cached": cached,
                        "elapsed_ms": round(elapsed_ms, 2),
                        "summary": redact_sensitive(summary)[:200],
                    },
                )
                self._audit_log.add(
                    request_id=context.request_id,
                    thread_id=context.thread_id,
                    port=context.port.value,
                    user_id=context.user_id,
                    event=f"tool.{call.name}",
                    detail=f"ok={ok}",
                )
                messages.append({"role": "tool", "tool_call_id": call.id, "content": tool_message})

        if not finished:
            yield AgentEvent("delta", {"text": "\n（已达到模型调用上限，以上为当前已生成内容。）"})
        self._audit_log.add(
            request_id=context.request_id,
            thread_id=context.thread_id,
            port=context.port.value,
            user_id=context.user_id,
            event="agent.finished",
            detail=f"iterations={iterations} finished={finished}",
        )

    async def _delegate(
        self,
        call: ToolCall,
        *,
        context: RunContext,
        tool_context: ToolContext,
        state: RequestExecutionState,
    ) -> tuple[bool, str, str, float]:
        """运行子智能体并返回 (ok, 给主模型的工具消息, 摘要, 耗时毫秒)。"""
        started = time.perf_counter()

        def fail(code: ErrorCode, message: str) -> tuple[bool, str, str, float]:
            payload = json.dumps({"ok": False, "error_code": code.value, "message": message}, ensure_ascii=False)
            return False, payload, message, (time.perf_counter() - started) * 1000

        subagent_name = str(call.arguments.get("subagent", "")).strip()
        task = str(call.arguments.get("task", "")).strip()
        if state.call_count >= self._settings.agent_tool_call_limit:
            return fail(ErrorCode.TOOL_BUDGET_EXCEEDED, "本请求工具调用次数已达上限。")
        if time.monotonic() - state.started_monotonic >= self._settings.request_tool_deadline_seconds:
            return fail(ErrorCode.TOOL_TIMEOUT, "本请求工具执行已超过总时长上限。")
        if not subagent_name or not task:
            return fail(ErrorCode.PARAM_VALIDATION_FAILED, "subagent 与 task 均不能为空。")
        allowed = {agent.name: agent for agent in self._allowed_subagents(context.port)}
        subagent = allowed.get(subagent_name)
        if subagent is None:
            return fail(ErrorCode.FORBIDDEN, f"子智能体不存在或当前业务端不可用：{subagent_name}")
        state.call_count += 1

        allowed_names = set(subagent.tools)
        tools = [tool for tool in self._policy.allowed_tools(context.port) if tool.name in allowed_names]
        schemas = openai_tool_schemas(tools)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": subagent.system_prompt},
            {"role": "user", "content": task},
        ]
        for _ in range(self._settings.agent_model_call_limit):
            text_parts: list[str] = []
            sub_calls: tuple[ToolCall, ...] = ()
            async for event in self._runtime.stream(messages, schemas):
                if isinstance(event, TextDelta):
                    text_parts.append(event.text)
                elif isinstance(event, ToolCallsReady):
                    sub_calls = event.calls
            text = "".join(text_parts).strip()
            if not sub_calls:
                content = json.dumps({"ok": True, "content": text}, ensure_ascii=False)
                return True, content, text or "子智能体未返回内容。", (time.perf_counter() - started) * 1000
            messages.append(
                {
                    "role": "assistant",
                    "content": text or None,
                    "tool_calls": [self._wire_tool_call(sub_call) for sub_call in sub_calls],
                }
            )
            for sub_call in sub_calls:
                record = await self._executor.execute(
                    tool_name=sub_call.name,
                    arguments=sub_call.arguments,
                    context=tool_context,
                    state=state,
                )
                messages.append({"role": "tool", "tool_call_id": sub_call.id, "content": record.to_message()})
        return fail(ErrorCode.TOOL_TIMEOUT, "子智能体达到调用上限，未完成任务。")

    @staticmethod
    def _wire_tool_call(call: ToolCall) -> dict[str, Any]:
        return {
            "id": call.id,
            "type": "function",
            "function": {"name": call.name, "arguments": json.dumps(call.arguments, ensure_ascii=False)},
        }