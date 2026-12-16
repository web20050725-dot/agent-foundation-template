"""测试公共夹具与 SSE 解析辅助。"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from config import PROJECT_ROOT, Settings
from src.api.application import create_app

TEST_TOKEN = "test-token"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        access_tokens=(TEST_TOKEN,),
        knowledge_dir=str(PROJECT_ROOT / "data" / "knowledge"),
        chat_stream_heartbeat_seconds=5.0,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Access-Token": TEST_TOKEN}


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    """把 SSE 响应体解析为 (事件名, 数据) 列表；忽略注释帧。"""
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.split("\n\n"):
        block = block.strip()
        if not block or block.startswith(":"):
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:"):].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events