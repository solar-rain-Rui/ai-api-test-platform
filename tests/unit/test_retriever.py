"""T07：检索器测试。"""

from pathlib import Path
import uuid

import chromadb
import pytest
from chromadb.config import Settings

from ai_api_test_platform.rag import (
    FakeEmbedding,
    Retriever,
    RetrieverError,
    VectorStore,
    build_query,
)
from ai_api_test_platform.schemas import ApiOperation, ApiParameter, BusinessRule

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def make_store() -> VectorStore:
    client = chromadb.EphemeralClient(
        settings=Settings(anonymized_telemetry=False)
    )
    return VectorStore(client=client, collection_name=f"test_{uuid.uuid4().hex}")


def make_rule(rule_id: str, content: str, section: str | None = "规则") -> BusinessRule:
    return BusinessRule(
        rule_id=rule_id,
        content=content,
        source_file="rules.md",
        section=section,
        chunk_index=0,
        source_locator="line 1",
        document_hash="hash",
    )


def make_operation() -> ApiOperation:
    return ApiOperation(
        operation_id="createUser",
        path="/api/users",
        method="POST",
        summary="创建用户",
        description="创建一个新用户",
        parameters=[
            ApiParameter(
                name="userId",
                location="path",
                required=True,
                data_type="integer",
                description="用户 ID",
            )
        ],
        request_body={
            "required": True,
            "content": {
                "application/json": {
                    "type": "object",
                    "properties": {
                        "username": {"type": "string", "description": "用户名"},
                        "age": {"type": "integer"},
                    },
                }
            },
        },
        source_ref="paths./api/users.post",
    )


def test_build_query_contains_key_fields():
    query = build_query(make_operation())

    assert "POST /api/users" in query
    assert "创建用户" in query
    assert "创建一个新用户" in query
    assert "userId" in query
    assert "username" in query
    assert "用户 ID" in query


def test_retrieve_returns_ranked_rules():
    store = make_store()
    rules = [
        make_rule("rule_a", "用户名必须唯一"),
        make_rule("rule_b", "密码至少 8 位"),
        make_rule("rule_c", "年龄 0 到 120"),
    ]
    store.upsert_rules(
        rules,
        [[1.0, 0.0, 0.0, 0.0], [0.9, 0.1, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]],
    )
    embedding = FakeEmbedding(
        dimension=4, vectors={"查询用户规则": [1.0, 0.0, 0.0, 0.0]}
    )
    retriever = Retriever(embedding, store, top_k=2)

    results = retriever.retrieve("查询用户规则")

    assert [result.rule.rule_id for result in results] == ["rule_a", "rule_b"]
    assert [result.rank for result in results] == [1, 2]
    assert results[0].distance <= results[1].distance


def test_retrieve_returns_empty_for_empty_store():
    retriever = Retriever(FakeEmbedding(dimension=4), make_store(), top_k=2)

    assert retriever.retrieve("任意查询") == []


def test_empty_query_raises():
    retriever = Retriever(FakeEmbedding(dimension=4), make_store(), top_k=2)

    with pytest.raises(RetrieverError):
        retriever.retrieve("   ")


def test_top_k_override():
    store = make_store()
    rules = [make_rule(f"rule_{index}", f"规则 {index}") for index in range(3)]
    store.upsert_rules(
        rules,
        [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]],
    )
    retriever = Retriever(
        FakeEmbedding(dimension=4, vectors={"q": [1.0, 0.0, 0.0, 0.0]}),
        store,
        top_k=3,
    )

    assert len(retriever.retrieve("q", top_k=1)) == 1


def test_metadata_is_reconstructed():
    store = make_store()
    rule = make_rule("rule_a", "用户名必须唯一", section="用户注册")
    store.upsert_rules([rule], [[1.0, 0.0, 0.0, 0.0]])
    retriever = Retriever(
        FakeEmbedding(dimension=4, vectors={"q": [1.0, 0.0, 0.0, 0.0]}),
        store,
        top_k=1,
    )

    result = retriever.retrieve("q")[0]

    assert result.rule.rule_id == "rule_a"
    assert result.rule.source_file == "rules.md"
    assert result.rule.section == "用户注册"
    assert result.rule.source_locator == "line 1"
    assert result.rule.document_hash == "hash"
    assert isinstance(result.distance, float)


def test_retrieve_for_operation_uses_built_query():
    store = make_store()
    rule = make_rule("rule_a", "用户名必须唯一")
    store.upsert_rules([rule], [[1.0, 0.0, 0.0, 0.0]])
    retriever = Retriever(FakeEmbedding(dimension=4), store, top_k=1)

    results = retriever.retrieve_for_operation(make_operation())

    assert len(results) == 1
    assert results[0].rule.rule_id == "rule_a"


def test_invalid_top_k_raises():
    with pytest.raises(RetrieverError):
        Retriever(FakeEmbedding(dimension=4), make_store(), top_k=0)
