"""在线容量与同会话串行控制。

模板为单进程实现；多实例部署时把这两处状态迁移到 Redis（计数器 + 分布式锁 + TTL）。
"""

from __future__ import annotations

import asyncio

from src.infra.exceptions import BusinessError, ErrorCode


class CapacityPool:
    """全进程在线并发上限；超过时立即拒绝而不是无限排队。"""

    def __init__(self, total: int) -> None:
        if total < 1:
            raise ValueError("并发上限必须大于 0")
        self._total = total
        self._used = 0
        self._lock = asyncio.Lock()

    @property
    def used(self) -> int:
        return self._used

    async def acquire(self) -> None:
        async with self._lock:
            if self._used >= self._total:
                raise BusinessError(
                    ErrorCode.SERVICE_BUSY,
                    "在线并发已达上限。",
                    http_status=429,
                    public_message="当前请求较多，请稍后再试。",
                )
            self._used += 1

    def release(self) -> None:
        self._used = max(0, self._used - 1)


class ThreadLockManager:
    """同一 thread_id 同一时间只允许一个请求执行，避免消息交错。"""

    def __init__(self) -> None:
        self._active: set[str] = set()

    def acquire(self, thread_id: str) -> None:
        if thread_id in self._active:
            raise BusinessError(
                ErrorCode.SERVICE_BUSY,
                f"会话 {thread_id} 正在处理上一条消息。",
                http_status=409,
                public_message="当前会话正在处理上一条消息，请稍后再试。",
            )
        self._active.add(thread_id)

    def release(self, thread_id: str) -> None:
        self._active.discard(thread_id)