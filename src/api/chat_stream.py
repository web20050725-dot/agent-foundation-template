"""双端聊天共用核心：准入、会话串行、智能体执行与 SSE 输出。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from time import perf_counter
from uuid import uuid4

from fastapi import Request
from starlette.responses import StreamingResponse

from src.api.sse import HEARTBEAT, format_sse
from src.infra.exceptions import AppError, ErrorCode, InfrastructureError
from src.infra.logging import get_logger, get_request_id
from src.schema.api_schema import ChatRequest, PortType, StreamEventType
from src.schema.context import RunContext
from src.utils.auth import Identity

logger = get_logger(__name__)

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


async def chat_core(
    *,
    request: Request,
    payload: ChatRequest,
    port: PortType,
    identity: Identity,
) -> StreamingResponse:
    """处理一次聊天请求并返回 SSE 流。

    非流式错误（未就绪、繁忙、会话占用）直接抛 AppError，由全局处理器转 JSON；
    流开始后的错误通过 error 事件返回，客户端以 done/error 作为终态。
    """
    app = request.app
    settings = app.state.settings
    if not getattr(app.state, "startup_complete", False):
        raise InfrastructureError(
            ErrorCode.SERVICE_NOT_READY,
            "服务尚未完成启动装配。",
            http_status=503,
            public_message="服务尚未就绪，请稍后再试。",
            retryable=True,
        )

    request_id = get_request_id()
    thread_id = payload.thread_id or uuid4().hex
    pool = app.state.capacity_pool
    locks = app.state.thread_locks
    await pool.acquire()
    try:
        locks.acquire(thread_id)
    except AppError:
        pool.release()
        raise

    context = RunContext(request_id=request_id, thread_id=thread_id, port=port, user_id=identity.user_id)
    history = app.state.conversation_store.get(thread_id)
    supervisor = app.state.supervisor
    conversations = app.state.conversation_store
    audit_log = app.state.audit_log

    async def event_generator() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
        started = perf_counter()

        async def producer() -> None:
            try:
                async for event in supervisor.run(message=payload.message, context=context, history=history):
                    await queue.put(("agent", {"type": event.type, "data": event.data}))
                await queue.put(("done", {}))
            except AppError as exc:
                await queue.put(("error", {"code": exc.code.value, "message": exc.public_message}))
            except asyncio.CancelledError:
                raise
            except Exception:
                # 流已开始，不能再改 HTTP 状态码，转为 error 事件返回。
                logger.exception("chat stream failed request_id=%s", context.request_id)
                await queue.put(
                    (
                        "error",
                        {"code": ErrorCode.INTERNAL_ERROR.value, "message": "服务内部错误，请稍后再试。"},
                    )
                )

        task = asyncio.create_task(producer())
        answer_parts: list[str] = []
        completed = False
        try:
            yield format_sse(
                StreamEventType.META.value,
                {"request_id": context.request_id, "thread_id": thread_id, "port": port.value},
            )
            while True:
                try:
                    kind, data = await asyncio.wait_for(
                        queue.get(), timeout=settings.chat_stream_heartbeat_seconds
                    )
                except TimeoutError:
                    # 长任务期间定期发注释帧，避免代理按空闲超时断开连接。
                    yield HEARTBEAT
                    continue
                if kind == "done":
                    completed = True
                    break
                if kind == "error":
                    yield format_sse(StreamEventType.ERROR.value, data)
                    break
                event_type = data["type"]
                if event_type == "delta":
                    text = str(data["data"].get("text", ""))
                    answer_parts.append(text)
                    yield format_sse(StreamEventType.DELTA.value, {"text": text})
                elif event_type == "tool":
                    yield format_sse(StreamEventType.TOOL.value, data["data"])
            if completed:
                answer = "".join(answer_parts)
                conversations.append_turn(thread_id, payload.message, answer)
                audit_log.add(
                    request_id=context.request_id,
                    thread_id=thread_id,
                    port=port.value,
                    user_id=identity.user_id,
                    event="chat.completed",
                    detail=f"answer_chars={len(answer)}",
                )
                yield format_sse(
                    StreamEventType.DONE.value,
                    {
                        "status": "completed",
                        "thread_id": thread_id,
                        "elapsed_ms": round((perf_counter() - started) * 1000, 2),
                    },
                )
            else:
                audit_log.add(
                    request_id=context.request_id,
                    thread_id=thread_id,
                    port=port.value,
                    user_id=identity.user_id,
                    event="chat.failed",
                    detail="stream ended with error",
                )
        except asyncio.CancelledError:
            audit_log.add(
                request_id=context.request_id,
                thread_id=thread_id,
                port=port.value,
                user_id=identity.user_id,
                event="chat.cancelled",
                detail="client disconnected",
            )
            raise
        finally:
            if not task.done():
                task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            locks.release(thread_id)
            pool.release()

    return StreamingResponse(event_generator(), media_type="text/event-stream", headers=_SSE_HEADERS)