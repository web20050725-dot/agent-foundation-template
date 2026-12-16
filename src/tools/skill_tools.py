"""读取业务方法 Skill 的工具。"""

from __future__ import annotations

import json
from typing import Any

from src.agent.skills import SkillCatalog
from src.schema.api_schema import PortType
from src.tools.base import Tool, ToolContext


def build_read_skill_tool(catalog: SkillCatalog) -> Tool:
    """创建 read_skill 工具；只会返回当前业务端可用的 Skill 正文。"""

    async def read_skill(arguments: dict[str, Any], context: ToolContext) -> str:
        name = str(arguments.get("name", "")).strip()
        skill = catalog.get_allowed(name, context.port)
        if skill is None:
            return json.dumps(
                {"ok": False, "error": "技能不存在或当前业务端不可用。"},
                ensure_ascii=False,
            )
        return skill.body

    return Tool(
        name="read_skill",
        description="读取指定业务方法 Skill 的完整内容；可用名称见系统提示词中的技能目录。",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Skill 名称，例如 general-qa。"},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
        handler=read_skill,
        ports=frozenset(PortType),
    )