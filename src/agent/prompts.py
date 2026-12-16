"""提示词模板加载；提示词不硬编码在 Python 代码里，统一放 prompts.yaml 版本化。"""

from __future__ import annotations

from pathlib import Path

import yaml

REQUIRED_PROMPT_KEYS = (
    "supervisor_system",
    "user_port",
    "admin_port",
    "skill_section_header",
    "subagent_section_header",
    "delegation_instruction",
)


def load_prompts(path: Path) -> dict[str, str]:
    """读取并校验提示词 YAML；缺少必需键时在启动阶段直接失败。"""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"提示词文件格式错误：{path}")
    missing = [
        key
        for key in REQUIRED_PROMPT_KEYS
        if not isinstance(raw.get(key), str) or not raw[key].strip()
    ]
    if missing:
        raise ValueError(f"提示词缺少必需项：{', '.join(missing)}")
    return {str(key): str(value) for key, value in raw.items() if isinstance(value, str)}