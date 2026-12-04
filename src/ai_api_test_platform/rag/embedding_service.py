"""Embedding 服务。

把「文本 -> 向量」封装成可替换的组件：
- FakeEmbedding：确定性小向量，测试用，不下载模型、不依赖网络；
- BgeEmbedding：真实本地 BGE，演示用，首次调用会下载/加载模型。

文档向量和 Query 向量都通过同一套 embed 方法生成，保证预处理一致。
"""

from __future__ import annotations

import hashlib
import math
import random
from abc import ABC, abstractmethod

from ..config import get_config

__all__ = ["BaseEmbedding", "EmbeddingError", "FakeEmbedding", "BgeEmbedding"]


class EmbeddingError(Exception):
    """Embedding 输入非法，或模型加载/推理失败时抛出。"""


class BaseEmbedding(ABC):
    """所有 Embedding 服务统一实现的接口。"""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """把一批文本编码成向量，返回数量必须与输入数量一致。"""

    def embed_one(self, text: str) -> list[float]:
        """编码单条文本，便于检索 Query 使用。"""
        return self.embed([text])[0]


def _validate_texts(texts: list[str]) -> None:
    """在进入模型之前先拦截明显非法的输入，错误信息更直接。"""
    if not isinstance(texts, list):
        raise EmbeddingError("texts 必须是字符串列表")
    for text in texts:
        if not isinstance(text, str):
            raise EmbeddingError("texts 中每一项都必须是字符串")
        if not text.strip():
            raise EmbeddingError("texts 中不能包含空字符串")


class FakeEmbedding(BaseEmbedding):
    """确定性的假 Embedding，用于单元测试和离线集成测试。

    默认用文本的 SHA-256 作为随机种子，生成固定维度、单位长度的向量。
    同样的文本永远得到同样的向量；不会下载模型，也不依赖网络。

    vectors 参数允许测试指定“文本 -> 精确向量”的映射，
    这样检索顺序可以完全可控。
    """

    def __init__(
        self,
        dimension: int = 8,
        vectors: dict[str, list[float]] | None = None,
    ) -> None:
        if dimension <= 0:
            raise ValueError("dimension 必须大于 0")
        self.dimension = dimension
        self._vectors = dict(vectors or {})

    def embed(self, texts: list[str]) -> list[list[float]]:
        _validate_texts(texts)
        return [self._vector_for(text) for text in texts]

    def _vector_for(self, text: str) -> list[float]:
        custom = self._vectors.get(text)
        if custom is not None:
            if len(custom) != self.dimension:
                raise EmbeddingError("自定义向量维度与 dimension 不一致")
            return list(custom)

        seed = int.from_bytes(
            hashlib.sha256(text.encode("utf-8")).digest()[:8], "big"
        )
        rng = random.Random(seed)
        values = [rng.uniform(-1.0, 1.0) for _ in range(self.dimension)]
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]


class BgeEmbedding(BaseEmbedding):
    """真实本地 BGE 模型（sentence-transformers，CPU）。

    模型名从配置 BGE_MODEL_NAME 读取；sentence-transformers 和模型权重
    都是延迟加载的，只有真正调用 embed 时才触发下载/加载。
    """

    def __init__(self, model_name: str | None = None, device: str = "cpu") -> None:
        config = get_config()
        self.model_name = model_name or config.bge_model_name
        self.device = device
        self._model = None

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingError(
                "未安装 sentence-transformers，请先执行 pip install -e '.[rag]'"
            ) from exc
        self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        _validate_texts(texts)
        model = self._load_model()
        # BGE 推荐把向量归一化，配合 cosine 距离使用
        vectors = model.encode(texts, normalize_embeddings=True)
        return [list(map(float, vector)) for vector in vectors]
