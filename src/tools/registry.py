"""工具注册表：集中登记工具，并按需生成 OpenAI function-calling 协议描述。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from src.tools.base import Tool

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


class ToolRegistry:
    """工具名到 Tool 的映射；重名或非法命名在注册时直接失败。"""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not _NAME_PATTERN.match(tool.name):
            raise ValueError(f"非法工具名：{tool.name}（需为小写字母开头的 snake_case）")
        if tool.name in self._tools:
            raise ValueError(f"工具名称重复注册：{tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools


def openai_tool_schemas(tools: Sequence[Tool]) -> list[dict[str, Any]]:
    """把 Tool 列表转成 OpenAI Chat Completions 的 tools 参数格式。"""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]