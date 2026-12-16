"""单次请求的运行上下文。"""

from __future__ import annotations

from dataclasses import dataclass

from src.schema.api_schema import PortType


@dataclass(frozen=True)
class RunContext:
    """贯穿一次聊天请求的只读上下文，不携带任何模型密钥。"""

    request_id: str
    thread_id: str
    port: PortType
    user_id: str