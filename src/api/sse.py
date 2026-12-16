"""SSE（Server-Sent Events）格式化工具。"""

from __future__ import annotations

import json
from typing import Any

HEARTBEAT = ": keep-alive\n\n"


def format_sse(event: str, data: dict[str, Any]) -> str:
    """按 SSE 规范拼一条事件；JSON 序列化为单行，避免破坏帧边界。"""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"