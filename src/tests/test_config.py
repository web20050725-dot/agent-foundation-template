"""配置加载优先级与校验测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from config import PROJECT_ROOT, load_settings, resolve_project_path

_ENV_KEYS = (
    "APP_ENV",
    "ACCESS_TOKENS",
    "LOG_LEVEL",
    "LLM_BASE_URL",
    "LLM_API_KEY",
    "LLM_MODEL",
    "LLM_TEMPERATURE",
    "LLM_TIMEOUT_SECONDS",
    "AGENT_TOTAL_CONCURRENCY",
    "AGENT_MODEL_CALL_LIMIT",
    "AGENT_TOOL_CALL_LIMIT",
    "REQUEST_TOOL_DEADLINE_SECONDS",
    "TOOL_TIMEOUT_SECONDS",
    "CHAT_STREAM_HEARTBEAT_SECONDS",
    "KNOWLEDGE_DIR",
    "KNOWLEDGE_TOP_K",
)

_MISSING_CONFIG = Path(__file__).resolve().parent / "__not_exists__.conf"


def test_load_settings_file_wins_over_environment(tmp_path, monkeypatch):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    conf = tmp_path / "app.conf"
    conf.write_text(
        "LOG_LEVEL=DEBUG\nACCESS_TOKENS=alpha,beta\nAGENT_TOOL_CALL_LIMIT=3\n",
        encoding="utf-8",
    )
    settings = load_settings(conf)
    assert settings.log_level == "DEBUG"
    assert settings.access_tokens == ("alpha", "beta")
    assert settings.agent_tool_call_limit == 3


def test_load_settings_defaults(monkeypatch):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    settings = load_settings(_MISSING_CONFIG)
    assert settings.access_tokens == ("dev-token",)
    assert settings.llm_enabled is False
    assert settings.agent_total_concurrency == 4


def test_load_settings_rejects_non_positive(tmp_path):
    conf = tmp_path / "app.conf"
    conf.write_text("AGENT_TOOL_CALL_LIMIT=0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="必须大于 0"):
        load_settings(conf)


def test_load_settings_rejects_invalid_temperature(tmp_path):
    conf = tmp_path / "app.conf"
    conf.write_text("LLM_TEMPERATURE=3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="llm_temperature"):
        load_settings(conf)


def test_resolve_project_path_relative_and_absolute(tmp_path):
    relative = resolve_project_path("data/knowledge")
    assert relative == (PROJECT_ROOT / "data" / "knowledge").resolve()
    absolute = resolve_project_path(tmp_path)
    assert absolute == tmp_path