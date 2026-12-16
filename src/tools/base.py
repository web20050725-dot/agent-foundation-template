"""工具数据结构。

工具只做一件事：接收已校验的参数字典和请求上下文，返回给模型看的字符串回执。
工具能做什么、谁能调用由端口白名单（Tool.ports）和执行器统一控制。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from src.schema.api_schema import PortType


@dataclass(frozen=True)
class ToolContext:
    """工具执行时可见的只读上下文。"""

    request_id: str
    thread_id: str
    port: PortType
    user_id: str


ToolHandler = Callable[[dict[str, Any], ToolContext], Awaitable[str]]


@dataclass(frozen=True)
class Tool:
    """一个可被智能体调用的工具。

    Attributes:
        name: 稳定工具名，供模型调用与 YAML 子智能体引用。
        description: 给模型看的能力说明。
        parameters: JSON Schema 对象，描述参数结构。
        handler: 异步处理函数，返回文本或 JSON 字符串。
        ports: 允许调用该工具的业务端；不在此集合内的端会得到 FORBIDDEN。
    """

    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler
    ports: frozenset[PortType] = field(default_factory=lambda: frozenset(PortType))