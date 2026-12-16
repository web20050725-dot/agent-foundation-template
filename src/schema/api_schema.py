"""对外 HTTP 请求/响应模型与业务端枚举。"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class PortType(StrEnum):
    """业务端类型；不同端使用不同提示词、Skill 范围与工具白名单。"""

    USER = "user"
    ADMIN = "admin"


class ChatRequest(BaseModel):
    """双端聊天共用请求体。"""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000, description="用户当前轮输入。")
    thread_id: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="会话编号；不传时由服务端生成。",
    )


class StreamEventType(StrEnum):
    """SSE 事件名约定。"""

    META = "meta"
    DELTA = "delta"
    TOOL = "tool"
    DONE = "done"
    ERROR = "error"