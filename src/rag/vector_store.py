"""向量存储协议与内存实现。

生产环境可替换为 Milvus（pymilvus）等向量数据库，保持 VectorStore 协议即可。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class VectorRecord:
    """一条待入库的知识分块及其向量。"""

    text: str
    source: str
    embedding: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SearchHit:
    """一条检索结果。source 用于回答时标注来源。"""

    text: str
    source: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


class VectorStore(Protocol):
    """向量库协议。"""

    def add(self, records: Sequence[VectorRecord]) -> None: ...

    def clear(self) -> None: ...

    async def search(self, query_embedding: Sequence[float], top_k: int) -> list[SearchHit]: ...


class InMemoryVectorStore:
    """基于余弦相似度的内存向量库，适合模板与单元测试。"""

    def __init__(self) -> None:
        self._records: list[VectorRecord] = []

    def add(self, records: Sequence[VectorRecord]) -> None:
        self._records.extend(records)

    def clear(self) -> None:
        self._records.clear()

    def __len__(self) -> int:
        return len(self._records)

    @staticmethod
    def _dot(left: Sequence[float], right: Sequence[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))

    async def search(self, query_embedding: Sequence[float], top_k: int) -> list[SearchHit]:
        if top_k < 1 or not self._records:
            return []
        scored: list[tuple[float, VectorRecord]] = []
        for record in self._records:
            if len(record.embedding) != len(query_embedding):
                continue
            # 入库向量与查询向量都做过 L2 归一化，点积即余弦相似度。
            scored.append((self._dot(query_embedding, record.embedding), record))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            SearchHit(text=record.text, source=record.source, score=score, metadata=record.metadata)
            for score, record in scored[:top_k]
        ]