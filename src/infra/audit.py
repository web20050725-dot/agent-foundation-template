"""请求级执行审计。

模板只保存在进程内环形缓冲区，方便演示与单测；
生产环境可替换为写入 MySQL、日志平台或消息队列的实现。
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class AuditRecord:
    request_id: str
    thread_id: str
    port: str
    user_id: str
    event: str
    detail: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AuditLog:
    """有界内存审计日志，超出容量自动淘汰最旧记录。"""

    def __init__(self, max_entries: int = 500) -> None:
        if max_entries < 1:
            raise ValueError("max_entries 必须大于 0")
        self._records: deque[AuditRecord] = deque(maxlen=max_entries)
        self._lock = threading.Lock()

    def add(self, *, request_id: str, thread_id: str, port: str, user_id: str, event: str, detail: str) -> None:
        record = AuditRecord(
            request_id=request_id,
            thread_id=thread_id,
            port=port,
            user_id=user_id,
            event=event,
            detail=detail,
            created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        with self._lock:
            self._records.append(record)

    def list_for_request(self, request_id: str) -> list[AuditRecord]:
        with self._lock:
            return [record for record in self._records if record.request_id == request_id]

    def recent(self, limit: int = 20) -> list[AuditRecord]:
        with self._lock:
            return list(self._records)[-max(0, limit):]

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)