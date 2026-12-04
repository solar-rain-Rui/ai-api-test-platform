"""T06：ChromaDB 向量存储测试。

行为测试注入 EphemeralClient（内存，不读写磁盘）；
另一个测试写入 storage/_test_chroma_persist（被 .gitignore 忽略）。
"""

from pathlib import Path
import uuid

import chromadb
import pytest
from chromadb.config import Settings

from ai_api_test_platform.rag import VectorStore, VectorStoreError
from ai_api_test_platform.schemas import BusinessRule

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PERSIST_DIR = PROJECT_ROOT / "storage" / "_test_chroma_persist"


def make_store() -> VectorStore:
    client = chromadb.EphemeralClient(
        settings=Settings(anonymized_telemetry=False)
    )
    return VectorStore(client=client, collection_name=f"test_{uuid.uuid4().hex}")


def make_rule(
    rule_id: str,
    content: str,
    document_hash: str = "hash",
    section: str | None = "注册",
    chunk_index: int = 0,
    source_locator: str | None = "line 1",
) -> BusinessRule:
    return BusinessRule(
        rule_id=rule_id,
        content=content,
        source_file="rules.md",
        section=section,
        chunk_index=chunk_index,
        source_locator=source_locator,
        document_hash=document_hash,
    )


def test_upsert_and_query_order():
    store = make_store()
    rules = [
        make_rule("rule_a", "a"),
        make_rule("rule_b", "b"),
        make_rule("rule_c", "c"),
    ]
    embeddings = [
        [1.0, 0.0, 0.0, 0.0],
        [0.9, 0.1, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
    ]

    assert store.upsert_rules(rules, embeddings) == 3
    records = store.query([1.0, 0.0, 0.0, 0.0], top_k=3)

    assert [record["rule_id"] for record in records] == ["rule_a", "rule_b", "rule_c"]
    assert records[0]["distance"] <= records[1]["distance"] <= records[2]["distance"]


def test_upsert_same_rule_is_idempotent():
    store = make_store()
    rule = make_rule("rule_a", "a")

    store.upsert_rules([rule], [[1.0, 0.0, 0.0, 0.0]])
    store.upsert_rules([rule], [[1.0, 0.0, 0.0, 0.0]])

    assert store.count() == 1


def test_metadata_roundtrip():
    store = make_store()
    rule = make_rule(
        "rule_a",
        "用户名必须唯一",
        section="用户注册",
        chunk_index=3,
        source_locator="line 7",
    )
    store.upsert_rules([rule], [[1.0, 0.0, 0.0, 0.0]])

    record = store.query([1.0, 0.0, 0.0, 0.0], top_k=1)[0]
    metadata = record["metadata"]

    assert record["content"] == "用户名必须唯一"
    assert metadata["rule_id"] == "rule_a"
    assert metadata["source_file"] == "rules.md"
    assert metadata["section"] == "用户注册"
    assert metadata["chunk_index"] == 3
    assert metadata["source_locator"] == "line 7"
    assert metadata["document_hash"] == "hash"


def test_empty_store_returns_empty_list():
    store = make_store()

    assert store.query([1.0, 0.0, 0.0, 0.0], top_k=3) == []


def test_top_k_is_respected():
    store = make_store()
    rules = [
        make_rule("rule_a", "a"),
        make_rule("rule_b", "b"),
        make_rule("rule_c", "c"),
    ]
    store.upsert_rules(
        rules,
        [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]],
    )

    assert len(store.query([1.0, 0.0, 0.0, 0.0], top_k=2)) == 2


def test_delete_by_document_hash():
    store = make_store()
    rules = [
        make_rule("rule_a", "a", document_hash="h1"),
        make_rule("rule_b", "b", document_hash="h1"),
        make_rule("rule_c", "c", document_hash="h2"),
    ]
    store.upsert_rules(
        rules,
        [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]],
    )
    assert store.count() == 3

    store.delete_by_document_hash("h1")

    assert store.count() == 1
    assert store.query([0.0, 0.0, 1.0, 0.0], top_k=3)[0]["rule_id"] == "rule_c"


def test_mismatched_lengths_raise():
    store = make_store()

    with pytest.raises(VectorStoreError):
        store.upsert_rules([make_rule("rule_a", "a")], [])


def test_invalid_top_k_raises():
    store = make_store()

    with pytest.raises(VectorStoreError):
        store.query([1.0, 0.0, 0.0, 0.0], top_k=0)


def test_persistence_across_instances():
    rule = make_rule(
        "rule_persist",
        "持久化规则",
        document_hash="persist",
        section=None,
        source_locator=None,
    )
    first = VectorStore(persist_dir=PERSIST_DIR, collection_name="persistence")
    first.upsert_rules([rule], [[1.0, 0.0, 0.0, 0.0]])

    second = VectorStore(persist_dir=PERSIST_DIR, collection_name="persistence")
    records = second.query([1.0, 0.0, 0.0, 0.0], top_k=1)

    assert second.count() == 1
    assert records[0]["rule_id"] == "rule_persist"
    assert records[0]["content"] == "持久化规则"
