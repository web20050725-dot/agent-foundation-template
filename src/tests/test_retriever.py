"""离线向量、切分与知识库检索测试。"""

from __future__ import annotations

import asyncio
import math

import pytest

from config import Settings, resolve_project_path
from src.rag.embeddings import HashingEmbedding
from src.rag.retriever import KnowledgeBase, chunk_text
from src.rag.vector_store import InMemoryVectorStore


def _cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def test_hashing_embedding_is_deterministic_and_semantic_by_overlap():
    embedding = HashingEmbedding(dim=128)

    async def scenario():
        vectors = await embedding.embed(["知识库检索流程", "知识库资料检索流程", "今天午餐吃什么"])
        return vectors

    first, similar, other = asyncio.run(scenario())
    assert first == first
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-6)
    assert _cosine(first, similar) > _cosine(first, other)


def test_chunk_text_splits_long_text_with_overlap():
    text = "第一段内容。" * 20 + "\n\n" + "第二段内容。" * 30
    chunks = chunk_text(text, chunk_size=80, overlap=10)
    assert len(chunks) >= 2
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert chunk_text("", chunk_size=80) == []
    with pytest.raises(ValueError):
        chunk_text(text, chunk_size=80, overlap=80)


def test_knowledge_base_search_returns_expected_source():
    settings = Settings()
    knowledge_base = KnowledgeBase(
        embedding=HashingEmbedding(),
        store=InMemoryVectorStore(),
        root=resolve_project_path(settings.knowledge_dir),
        default_top_k=3,
    )

    async def scenario():
        assert knowledge_base.is_ready is False
        await knowledge_base.build()
        sse_hits = await knowledge_base.search("SSE 流式 事件")
        model_hits = await knowledge_base.search("如何切换真实大模型")
        empty_hits = await knowledge_base.search("   ")
        return sse_hits, model_hits, empty_hits

    sse_hits, model_hits, empty_hits = asyncio.run(scenario())
    assert knowledge_base.is_ready is True
    assert knowledge_base.stats["documents"] == 2
    assert sse_hits
    assert sse_hits[0].source == "getting-started.md"
    assert model_hits
    assert model_hits[0].source == "faq.md"
    assert empty_hits == []


def test_knowledge_base_handles_missing_directory(tmp_path):
    knowledge_base = KnowledgeBase(
        embedding=HashingEmbedding(),
        store=InMemoryVectorStore(),
        root=tmp_path / "not-exists",
    )
    asyncio.run(knowledge_base.build())
    assert knowledge_base.is_ready is True
    assert knowledge_base.stats == {"documents": 0, "chunks": 0}
    assert asyncio.run(knowledge_base.search("任意问题")) == []