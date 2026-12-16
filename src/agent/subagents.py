"""YAML 子智能体配置的加载与校验。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.schema.api_schema import PortType
from src.tools.registry import ToolRegistry

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,63}$")


@dataclass(frozen=True)
class SubagentDef:
    """一个可被 delegate_task 委派的子智能体定义。"""

    name: str
    description: str
    system_prompt: str
    tools: tuple[str, ...]
    ports: frozenset[PortType]


def load_subagents(path: Path, registry: ToolRegistry) -> tuple[SubagentDef, ...]:
    """读取 subagents.yaml；工具必须已在注册表登记，否则启动失败。"""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict) or not isinstance(raw.get("agents"), list):
        raise ValueError(f"子智能体配置格式错误：{path}")
    result: list[SubagentDef] = []
    for item in raw["agents"]:
        if not isinstance(item, dict):
            raise ValueError("子智能体条目必须是映射")
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("子智能体 enabled 必须是布尔值")
        if not enabled:
            continue
        name = item.get("name")
        if not isinstance(name, str) or not _NAME_PATTERN.match(name):
            raise ValueError(f"非法子智能体名称：{name}")
        description = item.get("description")
        system_prompt = item.get("system_prompt")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"子智能体缺少 description：{name}")
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            raise ValueError(f"子智能体缺少 system_prompt：{name}")
        ports_raw = item.get("ports")
        if not isinstance(ports_raw, list) or not ports_raw:
            raise ValueError(f"子智能体缺少 ports：{name}")
        try:
            ports = frozenset(PortType(str(value)) for value in ports_raw)
        except ValueError as exc:
            raise ValueError(f"子智能体 ports 含未知业务端：{name}") from exc
        tools_raw = item.get("tools", [])
        if not isinstance(tools_raw, list) or not all(isinstance(value, str) for value in tools_raw):
            raise ValueError(f"子智能体 tools 必须是字符串列表：{name}")
        for tool_name in tools_raw:
            if registry.get(tool_name) is None:
                raise ValueError(f"子智能体 {name} 引用了未注册的工具：{tool_name}")
        result.append(
            SubagentDef(
                name=name,
                description=description.strip(),
                system_prompt=system_prompt.strip(),
                tools=tuple(tools_raw),
                ports=ports,
            )
        )
    names = [agent.name for agent in result]
    if len(names) != len(set(names)):
        raise ValueError("子智能体名称重复")
    return tuple(result)