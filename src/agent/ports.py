"""业务端提示词解析。"""

from __future__ import annotations

from collections.abc import Mapping

from src.schema.api_schema import PortType

_PORT_PROMPT_KEY = {
    PortType.USER: "user_port",
    PortType.ADMIN: "admin_port",
}


def port_prompt(port: PortType, prompts: Mapping[str, str]) -> str:
    """返回该业务端的专属指引。"""
    return prompts[_PORT_PROMPT_KEY[port]]