"""RAG 模块：Embedding、向量存储、检索。"""

from .embedding_service import (
    BaseEmbedding,
    BgeEmbedding,
    EmbeddingError,
    FakeEmbedding,
)
from .retriever import Retriever, RetrieverError, build_query
from .vector_store import DEFAULT_COLLECTION_NAME, VectorStore, VectorStoreError

__all__ = [
    "BaseEmbedding",
    "EmbeddingError",
    "FakeEmbedding",
    "BgeEmbedding",
    "VectorStore",
    "VectorStoreError",
    "DEFAULT_COLLECTION_NAME",
    "Retriever",
    "RetrieverError",
    "build_query",
]
