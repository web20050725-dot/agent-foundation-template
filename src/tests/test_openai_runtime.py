"""OpenAI 兼容流式运行时的离线测试（使用 httpx.MockTransport 模拟上游）。"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from config import Settings
from src.agent.runtime import OpenAICompatRuntime, StreamFinished, TextDelta, ToolCallsReady
from src.infra.exceptions import InfrastructureError


def _sse_bytes(chunks: list[dict]) -> bytes:
    lines = [f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks]
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


def _llm_settings() -> Settings:
    return Settings(
        llm_base_url="https://llm.example/v1",
        llm_api_key="sk-test-key",
        llm_model="demo-model",
        llm_temperature=0.1,
        llm_timeout_seconds=5.0,
    )


def test_openai_runtime_streams_text_deltas():
    recorded: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        body = _sse_bytes(
            [
                {"choices": [{"delta": {"content": "你好"}, "finish_reason": None}]},
                {"choices": [{"delta": {"content": "！"}, "finish_reason": "stop"}]},
            ]
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            runtime = OpenAICompatRuntime(_llm_settings(), http_client=client)
            events = [event async for event in runtime.stream([{"role": "user", "content": "hi"}], [])]
            return events

    events = asyncio.run(scenario())
    assert [event.text for event in events if isinstance(event, TextDelta)] == ["你好", "！"]
    assert isinstance(events[-1], StreamFinished)
    assert events[-1].reason == "stop"
    assert str(recorded[0].url) == "https://llm.example/v1/chat/completions"
    assert recorded[0].headers["authorization"] == "Bearer sk-test-key"
    payload = json.loads(recorded[0].content)
    assert payload["stream"] is True
    assert payload["model"] == "demo-model"


def test_openai_runtime_assembles_streamed_tool_call():
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        body = _sse_bytes(
            [
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {"name": "knowledge_search", "arguments": '{"query":'},
                                    }
                                ]
                            },
                            "finish_reason": None,
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {"index": 0, "function": {"arguments": '"模板架构"}'}}
                                ]
                            },
                            "finish_reason": "tool_calls",
                        }
                    ]
                },
            ]
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            runtime = OpenAICompatRuntime(_llm_settings(), http_client=client)
            tools = [{"type": "function", "function": {"name": "knowledge_search", "parameters": {}}}]
            events = [
                event async for event in runtime.stream([{"role": "user", "content": "模板"}], tools)
            ]
            return events

    events = asyncio.run(scenario())
    ready = [event for event in events if isinstance(event, ToolCallsReady)]
    assert len(ready) == 1
    call = ready[0].calls[0]
    assert call.id == "call_1"
    assert call.name == "knowledge_search"
    assert call.arguments == {"query": "模板架构"}


def test_openai_runtime_maps_http_error():
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(500, content=b"upstream exploded")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            runtime = OpenAICompatRuntime(_llm_settings(), http_client=client)
            async for _ in runtime.stream([{"role": "user", "content": "hi"}], []):
                pass

    with pytest.raises(InfrastructureError) as error:
        asyncio.run(scenario())
    assert error.value.code.value == "MODEL_ERROR"
    assert error.value.retryable is True
    assert error.value.http_status == 502
    assert "upstream exploded" not in error.value.public_message