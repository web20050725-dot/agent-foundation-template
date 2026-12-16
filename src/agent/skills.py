"""业务方法 Skill（src/SKILL/<name>/SKILL.md）的加载与端口过滤。

Skill 是给智能体看的 Markdown 操作规程，不是代码插件，也不是研发规范框架：
- frontmatter 的 name / description / metadata.ports 是唯一事实源；
- 加载阶段严格校验，非法或缺少范围在启动时直接报错，避免运行期静默失效。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.schema.api_schema import PortType

_PORTS_MAP: dict[str, frozenset[PortType]] = {
    "both": frozenset(PortType),
    "user": frozenset({PortType.USER}),
    "admin": frozenset({PortType.ADMIN}),
}


@dataclass(frozen=True)
class Skill:
    """一个已校验的业务方法。"""

    name: str
    description: str
    ports: frozenset[PortType]
    version: str
    progress_message: str
    body: str
    path: Path


class SkillCatalog:
    """Skill 目录集合；按业务端筛选可用方法。"""

    def __init__(self, skills: list[Skill]) -> None:
        self._skills = {skill.name: skill for skill in skills}

    @classmethod
    def load(cls, root: Path) -> SkillCatalog:
        """扫描 root/*/SKILL.md 并校验 frontmatter。"""
        if not root.is_dir():
            raise ValueError(f"Skill 目录不存在：{root}")
        skills: list[Skill] = []
        for path in sorted(root.glob("*/SKILL.md")):
            skills.append(_load_skill(path))
        if not skills:
            raise ValueError(f"Skill 目录为空：{root}")
        names = [skill.name for skill in skills]
        if len(names) != len(set(names)):
            raise ValueError("Skill 名称重复")
        return cls(skills)

    def all(self) -> list[Skill]:
        return sorted(self._skills.values(), key=lambda skill: skill.name)

    def allowed_for(self, port: PortType) -> list[Skill]:
        return [skill for skill in self.all() if port in skill.ports]

    def get_allowed(self, name: str, port: PortType) -> Skill | None:
        """按名称取 Skill；不存在或不属于当前端时返回 None。"""
        skill = self._skills.get(name)
        if skill is None or port not in skill.ports:
            return None
        return skill

    def catalog_text(self, port: PortType) -> str:
        """生成给系统提示词使用的技能目录。"""
        lines = [f"- {skill.name}: {skill.description}" for skill in self.allowed_for(port)]
        return "\n".join(lines)


def _load_skill(path: Path) -> Skill:
    raw = path.read_text(encoding="utf-8")
    parts = raw.split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError(f"Skill frontmatter 格式错误：{path}")
    header = yaml.safe_load(parts[1]) or {}
    if not isinstance(header, dict):
        raise ValueError(f"Skill frontmatter 必须是映射：{path}")
    name = header.get("name")
    if not isinstance(name, str) or name != path.parent.name:
        raise ValueError(f"Skill name 必须与目录名一致：{path}")
    description = header.get("description")
    if not isinstance(description, str) or not description.strip():
        raise ValueError(f"Skill 缺少 description：{path}")
    metadata = header.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError(f"Skill 缺少 metadata：{path}")
    scope = metadata.get("ports")
    if not isinstance(scope, str) or scope not in _PORTS_MAP:
        raise ValueError(f"Skill 的 metadata.ports 无效：{path}")
    body = parts[2].strip()
    if not body:
        raise ValueError(f"Skill 正文为空：{path}")
    return Skill(
        name=name,
        description=description.strip(),
        ports=_PORTS_MAP[scope],
        version=str(metadata.get("version", "0.0.0")),
        progress_message=str(metadata.get("progress_message", "正在处理。")),
        body=body,
        path=path,
    )