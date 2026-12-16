"""应用配置加载。

优先读取项目根目录的 app.conf，缺失时兼容 .env；配置文件中的值覆盖进程环境变量。
业务代码只通过 load_settings()/get_settings() 取配置，不直接散读 os.environ。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
CONF_PATH = PROJECT_ROOT / "app.conf"
ENV_PATH = PROJECT_ROOT / ".env"


@dataclass(frozen=True)
class Settings:
    """运行期配置；字段来自环境变量或配置文件，不在业务代码中硬编码。"""

    app_env: str = "development"
    access_tokens: tuple[str, ...] = ("dev-token",)
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_temperature: float = 0.1
    llm_timeout_seconds: float = 60.0
    agent_total_concurrency: int = 4
    agent_model_call_limit: int = 6
    agent_tool_call_limit: int = 8
    request_tool_deadline_seconds: float = 30.0
    tool_timeout_seconds: float = 10.0
    chat_stream_heartbeat_seconds: float = 15.0
    knowledge_dir: str = "data/knowledge"
    knowledge_top_k: int = 3
    log_level: str = "INFO"

    @property
    def llm_enabled(self) -> bool:
        """只有 Base URL、密钥、模型名都配置时才启用真实模型。"""
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)


def resolve_project_path(value: str | Path) -> Path:
    """把相对资源路径固定到项目根目录，避免受进程启动目录影响。"""
    path = Path(value)
    if path.is_absolute():
        return path
    return (PROJECT_ROOT / path).resolve()


def _default_config_path() -> Path | None:
    if CONF_PATH.is_file():
        return CONF_PATH
    if ENV_PATH.is_file():
        return ENV_PATH
    return None


def _get_str(values: Mapping[str, str], key: str, default: str) -> str:
    raw = values.get(key)
    if raw is None or not raw.strip():
        return default
    return raw.strip()


def _get_int(values: Mapping[str, str], key: str, default: int) -> int:
    raw = values.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _get_float(values: Mapping[str, str], key: str, default: float) -> float:
    raw = values.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def load_settings(config_file: Path | None = None) -> Settings:
    """加载配置；显式传入 config_file 时只读该文件与进程环境变量。"""
    # 复制一份，避免修改全局 os.environ，方便测试与多次加载。
    values: dict[str, str] = dict(os.environ)
    path = config_file if config_file is not None else _default_config_path()
    if path is not None and path.is_file():
        loaded = dotenv.dotenv_values(path, encoding="utf-8-sig")
        for key, value in loaded.items():
            if value is not None:
                values[key] = value

    tokens_raw = values.get("ACCESS_TOKENS", "dev-token")
    tokens = tuple(item.strip() for item in tokens_raw.split(",") if item.strip())
    if not tokens:
        raise ValueError("ACCESS_TOKENS 不能为空")

    settings = Settings(
        app_env=_get_str(values, "APP_ENV", "development"),
        access_tokens=tokens,
        llm_base_url=_get_str(values, "LLM_BASE_URL", ""),
        llm_api_key=_get_str(values, "LLM_API_KEY", ""),
        llm_model=_get_str(values, "LLM_MODEL", ""),
        llm_temperature=_get_float(values, "LLM_TEMPERATURE", 0.1),
        llm_timeout_seconds=_get_float(values, "LLM_TIMEOUT_SECONDS", 60.0),
        agent_total_concurrency=_get_int(values, "AGENT_TOTAL_CONCURRENCY", 4),
        agent_model_call_limit=_get_int(values, "AGENT_MODEL_CALL_LIMIT", 6),
        agent_tool_call_limit=_get_int(values, "AGENT_TOOL_CALL_LIMIT", 8),
        request_tool_deadline_seconds=_get_float(values, "REQUEST_TOOL_DEADLINE_SECONDS", 30.0),
        tool_timeout_seconds=_get_float(values, "TOOL_TIMEOUT_SECONDS", 10.0),
        chat_stream_heartbeat_seconds=_get_float(values, "CHAT_STREAM_HEARTBEAT_SECONDS", 15.0),
        knowledge_dir=_get_str(values, "KNOWLEDGE_DIR", "data/knowledge"),
        knowledge_top_k=_get_int(values, "KNOWLEDGE_TOP_K", 3),
        log_level=_get_str(values, "LOG_LEVEL", "INFO").upper(),
    )
    _validate_settings(settings)
    return settings


def _validate_settings(settings: Settings) -> None:
    positive_number_fields = (
        "llm_timeout_seconds",
        "agent_total_concurrency",
        "agent_model_call_limit",
        "agent_tool_call_limit",
        "request_tool_deadline_seconds",
        "tool_timeout_seconds",
        "chat_stream_heartbeat_seconds",
        "knowledge_top_k",
    )
    for field_name in positive_number_fields:
        if getattr(settings, field_name) <= 0:
            raise ValueError(f"配置项 {field_name} 必须大于 0")
    if not 0 <= settings.llm_temperature <= 2:
        raise ValueError("配置项 llm_temperature 必须在 0 到 2 之间")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程级缓存的配置对象。"""
    return load_settings()