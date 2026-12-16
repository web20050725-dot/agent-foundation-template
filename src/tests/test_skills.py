"""Skill 目录加载、端口过滤与 read_skill 工具测试。"""

from __future__ import annotations

import asyncio

import pytest

from config import PROJECT_ROOT
from src.agent.skills import SkillCatalog
from src.schema.api_schema import PortType
from src.tools.base import ToolContext
from src.tools.skill_tools import build_read_skill_tool

SKILL_ROOT = PROJECT_ROOT / "src" / "SKILL"


def test_catalog_loads_sample_skills():
    catalog = SkillCatalog.load(SKILL_ROOT)
    names = [skill.name for skill in catalog.all()]
    assert names == ["admin-ops", "general-qa"]
    assert [skill.name for skill in catalog.allowed_for(PortType.USER)] == ["general-qa"]
    assert [skill.name for skill in catalog.allowed_for(PortType.ADMIN)] == ["admin-ops", "general-qa"]
    general = catalog.get_allowed("general-qa", PortType.USER)
    assert general is not None
    assert general.version == "0.1.0"
    assert "通用知识问答" in general.body
    assert catalog.get_allowed("admin-ops", PortType.USER) is None


def test_catalog_rejects_invalid_skill(tmp_path):
    bad_dir = tmp_path / "bad-skill"
    bad_dir.mkdir()
    (bad_dir / "SKILL.md").write_text(
        "---\nname: bad-skill\ndescription: 无效范围\nmetadata:\n  ports: unknown\n---\n正文",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ports"):
        SkillCatalog.load(tmp_path)


def test_catalog_rejects_name_mismatch_and_missing_root(tmp_path):
    bad_dir = tmp_path / "other-name"
    bad_dir.mkdir()
    (bad_dir / "SKILL.md").write_text(
        "---\nname: wrong-name\ndescription: x\nmetadata:\n  ports: both\n---\n正文",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="目录名一致"):
        SkillCatalog.load(tmp_path)
    with pytest.raises(ValueError, match="不存在"):
        SkillCatalog.load(tmp_path / "missing")


def test_read_skill_tool_respects_port():
    catalog = SkillCatalog.load(SKILL_ROOT)
    tool = build_read_skill_tool(catalog)
    user_ctx = ToolContext(request_id="r1", thread_id="t1", port=PortType.USER, user_id="u1")
    admin_ctx = ToolContext(request_id="r1", thread_id="t1", port=PortType.ADMIN, user_id="u1")

    async def scenario():
        allowed = await tool.handler({"name": "general-qa"}, user_ctx)
        denied = await tool.handler({"name": "admin-ops"}, user_ctx)
        admin_ok = await tool.handler({"name": "admin-ops"}, admin_ctx)
        return allowed, denied, admin_ok

    allowed, denied, admin_ok = asyncio.run(scenario())
    assert "通用知识问答" in allowed
    assert '"ok": false' in denied or '"ok":false' in denied
    assert "管理端运行统计" in admin_ok