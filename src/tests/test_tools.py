"""工具注册、端口策略与执行器边界测试。"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.infra.exceptions import PolicyDeniedError
from src.schema.api_schema import PortType
from src.tools.base import Tool, ToolContext
from src.tools.execution import RequestExecutionState, ToolExecutor
from src.tools.policy import ToolPolicy
from src.tools.registry import ToolRegistry


async def _echo_handler(arguments: dict[str, Any], context: ToolContext) -> str:
    return f"echo:{arguments['text']}:{context.port.value}"


async def _slow_handler(arguments: dict[str, Any], context: ToolContext) -> str:
    del arguments, context
    await asyncio.sleep(0.2)
    return "late"


def _build_tools() -> tuple[ToolRegistry, ToolPolicy]:
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="echo",
            description="回显文本",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            handler=_echo_handler,
            ports=frozenset({PortType.USER}),
        )
    )
    registry.register(
        Tool(
            name="slow_tool",
            description="慢工具",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_slow_handler,
            ports=frozenset(PortType),
        )
    )
    return registry, ToolPolicy(registry)


def _context(port: PortType = PortType.USER) -> ToolContext:
    return ToolContext(request_id="r1", thread_id="t1", port=port, user_id="u1")


def test_policy_filters_by_port():
    registry, policy = _build_tools()
    assert [tool.name for tool in policy.allowed_tools(PortType.USER)] == ["echo", "slow_tool"]
    assert [tool.name for tool in policy.allowed_tools(PortType.ADMIN)] == ["slow_tool"]
    with pytest.raises(PolicyDeniedError):
        policy.get_allowed("echo", PortType.ADMIN)


def test_registry_rejects_duplicate_and_bad_name():
    registry, _ = _build_tools()
    duplicate = registry.get("echo")
    assert duplicate is not None
    with pytest.raises(ValueError, match="重复"):
        registry.register(duplicate)
    bad_tool = Tool(
        name="Bad-Name",
        description="x",
        parameters={},
        handler=_echo_handler,
    )
    with pytest.raises(ValueError, match="非法工具名"):
        registry.register(bad_tool)


def test_executor_success_and_cache():
    _, policy = _build_tools()
    executor = ToolExecutor(policy, timeout_seconds=1.0, max_calls_per_request=4, max_elapsed_seconds=5.0)
    state = RequestExecutionState()

    async def scenario():
        first = await executor.execute(
            tool_name="echo", arguments={"text": "hi"}, context=_context(), state=state
        )
        second = await executor.execute(
            tool_name="echo", arguments={"text": "hi"}, context=_context(), state=state
        )
        return first, second

    first, second = asyncio.run(scenario())
    assert first.ok is True
    assert first.content == "echo:hi:user"
    assert first.cached is False
    assert second.ok is True
    assert second.cached is True
    assert state.call_count == 1


def test_executor_rejects_bad_arguments_and_forbidden_port():
    _, policy = _build_tools()
    executor = ToolExecutor(policy, timeout_seconds=1.0, max_calls_per_request=4, max_elapsed_seconds=5.0)

    async def scenario():
        missing = await executor.execute(
            tool_name="echo", arguments={}, context=_context(), state=RequestExecutionState()
        )
        extra = await executor.execute(
            tool_name="echo",
            arguments={"text": "hi", "other": 1},
            context=_context(),
            state=RequestExecutionState(),
        )
        denied = await executor.execute(
            tool_name="echo", arguments={"text": "hi"}, context=_context(PortType.ADMIN), state=RequestExecutionState()
        )
        unknown = await executor.execute(
            tool_name="no_such_tool", arguments={}, context=_context(), state=RequestExecutionState()
        )
        return missing, extra, denied, unknown

    missing, extra, denied, unknown = asyncio.run(scenario())
    assert missing.ok is False
    assert missing.error_code == "PARAM_VALIDATION_FAILED"
    assert extra.ok is False
    assert extra.error_code == "PARAM_VALIDATION_FAILED"
    assert denied.ok is False
    assert denied.error_code == "FORBIDDEN"
    assert unknown.ok is False
    assert unknown.error_code == "TOOL_NOT_FOUND"


def test_executor_timeout_and_budget():
    _, policy = _build_tools()
    executor = ToolExecutor(policy, timeout_seconds=0.02, max_calls_per_request=1, max_elapsed_seconds=5.0)

    async def scenario():
        timed_out = await executor.execute(
            tool_name="slow_tool", arguments={}, context=_context(), state=RequestExecutionState()
        )
        state = RequestExecutionState()
        first = await executor.execute(
            tool_name="echo", arguments={"text": "a"}, context=_context(), state=state
        )
        second = await executor.execute(
            tool_name="echo", arguments={"text": "b"}, context=_context(), state=state
        )
        return timed_out, first, second

    timed_out, first, second = asyncio.run(scenario())
    assert timed_out.ok is False
    assert timed_out.error_code == "TOOL_TIMEOUT"
    assert first.ok is True
    assert second.ok is False
    assert second.error_code == "TOOL_BUDGET_EXCEEDED"