"""文本向量化接口与离线演示实现。

Embedding 是协议：生产环境替换为 bge-m3 / sentence-transformers / 远程 Embedding API
时，只需保持 async def embed(texts) -> list[list[float]] 的契约。
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Protocol

_WORD_PATTERN = re.compile(r"[a-z0-9]+")
_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]+")


class Embedding(Protocol):
    """文本向量模型协议。"""

    dim: int

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """把一批文本转成等长、可比较的向量。"""
        ...


class HashingEmbedding:
    """零依赖的确定性哈希向量，用于模板演示与离线测试。

    它只保证“相同词/字面片段更相似”，不具备真实语义理解能力；
    生产环境请替换为项目里的 bge-m3 等模型。
    """

    def __init__(self, dim: int = 256) -> None:
        if dim < 8:
            raise ValueError("dim 至少为 8")
        self.dim = dim

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        lowered = text.lower()
        tokens = _WORD_PATTERN.findall(lowered)
        for segment in _CJK_PATTERN.findall(lowered):
            tokens.extend(segment)  # 单字
            tokens.extend(segment[index:index + 2] for index in range(len(segment) - 1))  # 双字词
        return tokens

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in self._tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]