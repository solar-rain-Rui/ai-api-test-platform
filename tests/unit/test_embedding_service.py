"""T05：Embedding 服务测试（只用 Fake，不下载真实模型）。"""

import math

import pytest

from ai_api_test_platform.config import get_config
from ai_api_test_platform.rag import (
    BaseEmbedding,
    BgeEmbedding,
    EmbeddingError,
    FakeEmbedding,
)


def test_fake_embedding_returns_one_vector_per_text():
    embedding = FakeEmbedding(dimension=8)
    vectors = embedding.embed(["用户名必须唯一", "密码至少 8 位", "年龄 0 到 120"])

    assert len(vectors) == 3
    assert all(len(vector) == 8 for vector in vectors)


def test_fake_embedding_is_deterministic():
    embedding = FakeEmbedding(dimension=8)

    first = embedding.embed(["用户名必须唯一"])
    second = embedding.embed(["用户名必须唯一"])

    assert first == second


def test_fake_embedding_dimension_is_configurable():
    embedding = FakeEmbedding(dimension=4)

    assert len(embedding.embed_one("x")) == 4


def test_fake_embedding_uses_custom_vectors():
    embedding = FakeEmbedding(dimension=4, vectors={"query": [1.0, 0.0, 0.0, 0.0]})

    assert embedding.embed_one("query") == [1.0, 0.0, 0.0, 0.0]


def test_fake_embedding_vectors_are_unit_length():
    vector = FakeEmbedding(dimension=8).embed_one("x")

    assert math.isclose(sum(value * value for value in vector), 1.0, rel_tol=1e-9)


def test_fake_embedding_empty_input_returns_empty():
    assert FakeEmbedding().embed([]) == []


def test_fake_embedding_rejects_empty_string():
    with pytest.raises(EmbeddingError):
        FakeEmbedding().embed([""])


def test_fake_embedding_rejects_non_string():
    with pytest.raises(EmbeddingError):
        FakeEmbedding().embed([123])  # type: ignore[list-item]


def test_fake_embedding_rejects_invalid_dimension():
    with pytest.raises(ValueError):
        FakeEmbedding(dimension=0)


def test_custom_vector_dimension_mismatch_raises():
    embedding = FakeEmbedding(dimension=4, vectors={"x": [1.0, 0.0]})

    with pytest.raises(EmbeddingError):
        embedding.embed_one("x")


def test_base_embedding_cannot_be_instantiated():
    with pytest.raises(TypeError):
        BaseEmbedding()  # type: ignore[abstract]


def test_bge_embedding_uses_configured_model_name():
    # 只验证配置读取，不触发模型加载/下载
    embedding = BgeEmbedding()

    assert embedding.model_name == get_config().bge_model_name
    assert embedding.device == "cpu"
