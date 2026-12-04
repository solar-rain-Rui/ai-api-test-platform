"""T08：检索评测测试。"""

from pathlib import Path
import uuid

import chromadb
import pytest
from chromadb.config import Settings

from ai_api_test_platform.evaluation import (
    RetrievalEvaluationError,
    evaluate_retrieval,
    load_retrieval_dataset,
)
from ai_api_test_platform.ingestion import chunk_document, load_document
from ai_api_test_platform.rag import FakeEmbedding, Retriever, VectorStore
from ai_api_test_platform.schemas import BusinessRule, RetrievedRule

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_MD = (
    PROJECT_ROOT / "data" / "examples" / "business_rules" / "user_business_rules.md"
)
DATASET = PROJECT_ROOT / "data" / "evaluation" / "retrieval_dataset.json"
INVALID_DATASET = PROJECT_ROOT / "tests" / "fixtures" / "invalid_retrieval_dataset.json"


def make_retrieved(rule_id: str, rank: int = 1) -> RetrievedRule:
    rule = BusinessRule(
        rule_id=rule_id,
        content="x",
        source_file="rules.md",
        chunk_index=0,
        document_hash="hash",
    )
    return RetrievedRule(rule=rule, rank=rank, distance=0.1)


class StubRetriever:
    """只实现 retrieve 的测试替身，便于验证指标计算本身。"""

    def __init__(self, mapping, top_k: int = 3):
        self.mapping = mapping
        self.top_k = top_k

    def retrieve(self, query, top_k=None):
        return self.mapping.get(query, [])


def test_load_dataset_has_10_to_20_cases():
    dataset = load_retrieval_dataset(DATASET)

    assert 10 <= len(dataset) <= 20
    assert all(case["query"] for case in dataset)
    assert all(case["expected_rule_ids"] for case in dataset)


def test_dataset_expected_ids_exist_in_sample_rules():
    document = load_document(SAMPLE_MD)
    rules = chunk_document(document)
    known_ids = {rule.rule_id for rule in rules}
    dataset = load_retrieval_dataset(DATASET)

    for case in dataset:
        assert set(case["expected_rule_ids"]).issubset(known_ids)


def test_hit_and_recall_metrics():
    dataset = [
        {"query": "q1", "expected_rule_ids": ["a", "b"]},
        {"query": "q2", "expected_rule_ids": ["x"]},
    ]
    mapping = {
        "q1": [make_retrieved("a"), make_retrieved("c", rank=2)],
        "q2": [make_retrieved("y")],
    }

    result = evaluate_retrieval(StubRetriever(mapping), dataset, top_k=2)

    assert result.case_count == 2
    assert result.k == 2
    assert result.hit_at_k == pytest.approx(0.5)
    assert result.recall_at_k == pytest.approx(0.25)
    assert result.cases[0].hit is True
    assert result.cases[0].recall == pytest.approx(0.5)
    assert result.cases[1].hit is False
    assert result.cases[1].recall == 0.0


def test_empty_dataset_raises():
    with pytest.raises(RetrievalEvaluationError):
        evaluate_retrieval(StubRetriever({}), [])


def test_invalid_dataset_raises():
    with pytest.raises(RetrievalEvaluationError):
        load_retrieval_dataset(INVALID_DATASET)


def test_full_dataset_runs_with_fake_embeddings():
    document = load_document(SAMPLE_MD)
    rules = chunk_document(document)
    fake = FakeEmbedding(dimension=8)
    client = chromadb.EphemeralClient(
        settings=Settings(anonymized_telemetry=False)
    )
    store = VectorStore(client=client, collection_name=f"eval_{uuid.uuid4().hex}")
    store.upsert_rules(rules, fake.embed([rule.content for rule in rules]))
    retriever = Retriever(fake, store, top_k=3)

    dataset = load_retrieval_dataset(DATASET)
    result = evaluate_retrieval(retriever, dataset, top_k=3)

    assert result.case_count == len(dataset)
    assert 0.0 <= result.hit_at_k <= 1.0
    assert 0.0 <= result.recall_at_k <= 1.0
    assert len(result.cases) == len(dataset)
    assert isinstance(result.summary(), str)
