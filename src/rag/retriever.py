"""知识库切分、入库与检索入口。

模板把“文档 -> 分块 -> 向量 -> 检索”做成最小闭环：
- 文档目录默认为 data/knowledge，支持 .md / .txt；
- 入库在启动装配阶段完成（KnowledgeBase.build）；
- 检索由 knowledge_search 工具调用。
"""

from __future__ import annotations

import re
from pathlib import Path

from src.infra.logging import get_logger
from src.rag.embeddings import Embedding
from src.rag.vector_store import SearchHit, VectorRecord, VectorStore

logger = get_logger(__name__)


def chunk_text(text: str, *, chunk_size: int = 320, overlap: int = 40) -> list[str]:
    """按段落聚合切分文本；超长段落再按固定窗口重叠切分。"""
    if chunk_size < 50:
        raise ValueError("chunk_size 至少为 50")
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap 必须大于等于 0 且小于 chunk_size")
    normalized = re.sub(r"\n{3,}", "\n\n", text.strip())
    paragraphs = [part.strip() for part in normalized.split("\n\n") if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(current) + len(paragraph) + 2 <= chunk_size:
            current = f"{current}\n\n{paragraph}".strip()
            continue
        if current:
            chunks.append(current)
            current = ""
        start = 0
        while len(paragraph) - start > chunk_size:
            chunks.append(paragraph[start:start + chunk_size])
            start += chunk_size - overlap
        current = paragraph[start:]
    if current:
        chunks.append(current)
    return chunks


class KnowledgeBase:
    """本地知识库：负责加载文档、构建索引与相似度检索。"""

    def __init__(
        self,
        *,
        embedding: Embedding,
        store: VectorStore,
        root: Path,
        default_top_k: int = 3,
        chunk_size: int = 320,
        chunk_overlap: int = 40,
    ) -> None:
        self._embedding = embedding
        self._store = store
        self._root = root
        self._default_top_k = default_top_k
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._ready = False
        self._document_count = 0
        self._chunk_count = 0

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def stats(self) -> dict[str, int]:
        return {"documents": self._document_count, "chunks": self._chunk_count}

    async def build(self) -> None:
        """全量重建索引；文档目录不存在时按空知识库处理。"""
        self._store.clear()
        paths: list[Path] = []
        if self._root.is_dir():
            paths = sorted(
                path
                for path in self._root.rglob("*")
                if path.is_file() and path.suffix.lower() in {".md", ".txt"}
            )
        records: list[VectorRecord] = []
        for path in paths:
            content = path.read_text(encoding="utf-8", errors="replace")
            chunks = chunk_text(content, chunk_size=self._chunk_size, overlap=self._chunk_overlap)
            if not chunks:
                continue
            vectors = await self._embedding.embed(chunks)
            relative = path.relative_to(self._root).as_posix()
            for chunk, vector in zip(chunks, vectors, strict=True):
                records.append(VectorRecord(text=chunk, source=relative, embedding=vector))
        self._store.add(records)
        self._document_count = len(paths)
        self._chunk_count = len(records)
        self._ready = True
        logger.info("knowledge base ready: documents=%d chunks=%d root=%s", len(paths), len(records), self._root)

    async def search(self, query: str, top_k: int | None = None) -> list[SearchHit]:
        """返回与 query 最相似的知识分块；空查询或未就绪时返回空列表。"""
        cleaned = query.strip()
        if not cleaned or not self._ready:
            return []
        limit = top_k if top_k is not None and top_k > 0 else self._default_top_k
        query_vector = (await self._embedding.embed([cleaned]))[0]
        return await self._store.search(query_vector, limit)