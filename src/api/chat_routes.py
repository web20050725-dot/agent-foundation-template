"""双端聊天路由：企业/业务端可通过新增路由与 PortType 扩展。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import StreamingResponse

from src.api.chat_stream import chat_core
from src.schema.api_schema import ChatRequest, PortType
from src.utils.auth import Identity, get_identity

router = APIRouter(prefix="/api", tags=["聊天"])


@router.post("/user/chat", summary="用户端聊天（SSE 流式）")
async def user_chat(
    request: Request,
    payload: ChatRequest,
    identity: Annotated[Identity, Depends(get_identity)],
) -> StreamingResponse:
    return await chat_core(request=request, payload=payload, port=PortType.USER, identity=identity)


@router.post("/admin/chat", summary="管理端聊天（SSE 流式）")
async def admin_chat(
    request: Request,
    payload: ChatRequest,
    identity: Annotated[Identity, Depends(get_identity)],
) -> StreamingResponse:
    return await chat_core(request=request, payload=payload, port=PortType.ADMIN, identity=identity)