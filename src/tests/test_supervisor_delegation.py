"""总控智能体与子智能体委派流程测试（使用脚本化运行时，不依赖网络）。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from config import PROJECT_ROOT, Settings
from src.agent.bootstrap import build_agent_components
from src.agent.runtime import LLMEvent, TextDelta, ToolCall, ToolCallsReady
from src.infra.audit import AuditLog
from src.schema.api_schema import PortType
from src.schema.context import RunContext


class ScriptedRuntime:
    """按脚本依次产出事件，并记录每次调用收到的消息与工具。"""

    def __init__(self, steps: list[list[LLMEvent]]) -> None:
        self._steps = list(steps)
        self.calls: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []

    async def aclose(self) -> None:
        return None

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AsyncIterator[LLMEvent]:
        self.calls.append(([dict(message) for message in messages], list(tools)))
        step = self._steps.pop(0)
        for event in step:
            yield event


def _settings() -> Settings:
    return Settings(
        access_tokens=("test-token",),
        knowledge_dir=str(PROJECT_ROOT / "data" / "knowledge"),
    )


async def _collect(supervisor, message: str, port: PortType) -> list:
    context = RunContext(request_id="req-1", thread_id="thread-1", port=port, user_id="user-1")
    return [event async for event in supervisor.run(message=message, context=context)]


def test_delegate_task_runs_subagent_with_restricted_tools():
    runtime = ScriptedRuntime(
        [
            [
                ToolCallsReady(
                    calls=(
                        ToolCall(
                            id="call_delegate",
                            name="delegate_task",
                            arguments={"subagent": "knowledge_agent", "task": "检索模板架构说明"},
                        ),
                    )
                )
            ],
            [
                ToolCallsReady(
                    calls=(
                        ToolCall(
                            id="call_kb",
                            name="knowledge_search",
                            arguments={"query": "模板架构包含哪些模块"},
                        ),
                    )
                )
            ],
            [TextDelta("子智能体结论：模板由 api、agent、tools、SKILL、rag 五部分组成。")],
            [TextDelta("最终回答：模板架构分为五部分。")],
        ]
    )
    audit = AuditLog()

    async def scenario():
        components = await build_agent_components(settings=_settings(), audit_log=audit, runtime=runtime)
        events = await _collect(components.supervisor, "介绍一下模板架构", PortType.USER)
        return components, events

    components, events = asyncio.run(scenario())
    tool_ends = [event.data for event in events if event.type == "tool" and event.data["status"] == "end"]
    assert tool_ends[0]["name"] == "delegate_task"
    assert tool_ends[0]["ok"] is True
    assert "子智能体结论" in tool_ends[0]["summary"]

    deltas = "".join(event.data["text"] for event in events if event.type == "delta")
    assert "最终回答" in deltas

    # 第 2 次调用是子智能体：系统提示词来自 subagents.yaml，工具只含声明的两项。
    subagent_messages, subagent_tools = runtime.calls[1]
    assert "知识库检索专员" in subagent_messages[0]["content"]
    assert {item["function"]["name"] for item in subagent_tools} == {"knowledge_search", "read_skill"}

    # 第 3 次仍是子智能体（拿到工具回执后收尾）；第 4 次主智能体拿到委派结果后作答。
    main_messages, main_tools = runtime.calls[3]
    assert "delegate_task" in {item["function"]["name"] for item in main_tools}
    has_delegate_result = any(
        message.get("role") == "tool" and "子智能体结论" in message.get("content", "")
        for message in main_messages
    )
    assert has_delegate_result
    assert len(audit.list_for_request("req-1")) >= 2


def test_user_port_cannot_delegate_to_admin_only_subagent():
    runtime = ScriptedRuntime(
        [
            [
                ToolCallsReady(
                    calls=(
                        ToolCall(
                            id="call_delegate",
                            name="delegate_task",
                            arguments={"subagent": "ops_agent", "task": "统计审计记录"},
                        ),
                    )
                )
            ],
            [TextDelta("该能力仅管理端可用。")],
        ]
    )

    async def scenario():
        components = await build_agent_components(settings=_settings(), runtime=runtime)
        return await _collect(components.supervisor, "统计一下", PortType.USER)

    events = asyncio.run(scenario())
    tool_ends = [event.data for event in events if event.type == "tool" and event.data["status"] == "end"]
    assert tool_ends[0]["ok"] is False
    assert "不可用" in tool_ends[0]["summary"]
    # 用户端系统提示词里不应出现管理端专属子智能体
    first_messages, _ = runtime.calls[0]
    assert "ops_agent" not in first_messages[0]["content"]
    assert "knowledge_agent" in first_messages[0]["content"]