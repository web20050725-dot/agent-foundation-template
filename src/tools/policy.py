"""工具权限策略：按业务端筛出可用工具，未授权调用给出明确拒绝。

这是模板里最值得保留的安全边界之一：不要只靠提示词约束模型能调用什么，
执行层必须再次校验端口白名单。
"""

from __future__ import annotations

from src.infra.exceptions import BusinessError, ErrorCode, PolicyDeniedError
from src.schema.api_schema import PortType
from src.tools.base import Tool
from src.tools.registry import ToolRegistry


class ToolPolicy:
    """基于 Tool.ports 的白名单策略。"""

    def __init__(self, registry: ToolRegistry) -> None:
        self._registry = registry

    def allowed_tools(self, port: PortType) -> list[Tool]:
        """按注册顺序返回该业务端可用的工具。"""
        return [tool for tool in self._registry.all() if port in tool.ports]

    def get_allowed(self, name: str, port: PortType) -> Tool:
        """取工具并校验业务端权限；不存在或无权分别抛出明确错误。"""
        tool = self._registry.get(name)
        if tool is None:
            raise BusinessError(
                ErrorCode.TOOL_NOT_FOUND,
                f"工具不存在：{name}",
                http_status=404,
                public_message="请求的工具不存在。",
            )
        if port not in tool.ports:
            raise PolicyDeniedError(f"业务端 {port.value} 无权调用工具 {name}")
        return tool