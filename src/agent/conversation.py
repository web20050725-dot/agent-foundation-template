"""会话历史存储。

模板用进程内有界字典保存最近若干轮对话，重启即清空；
生产环境替换为 Redis（短期检查点）或 MySQL（长期会话）即可，接口保持一致。
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any


class ConversationStore:
    """按 thread_id 保存 user/assistant 消息，限制总线程数与单线程消息数。"""

    def __init__(self, *, max_messages: int = 20, max_threads: int = 1000) -> None:
        if max_messages < 2 or max_threads < 1:
            raise ValueError("max_messages 至少为 2，max_threads 至少为 1")
        self._max_messages = max_messages
        self._max_threads = max_threads
        self._threads: OrderedDict[str, list[dict[str, str]]] = OrderedDict()

    def get(self, thread_id: str) -> list[dict[str, Any]]:
        return [dict(item) for item in self._threads.get(thread_id, [])]

    def append_turn(self, thread_id: str, user_message: str, assistant_message: str) -> None:
        history = self._threads.setdefault(thread_id, [])
        history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": assistant_message})
        if len(history) > self._max_messages:
            del history[:-self._max_messages]
        self._threads.move_to_end(thread_id)
        while len(self._threads) > self._max_threads:
            self._threads.popitem(last=False)