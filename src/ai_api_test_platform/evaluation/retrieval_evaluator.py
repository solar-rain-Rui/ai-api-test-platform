"""RAG 检索评测：Hit@K / Recall@K。

对每条评测数据执行检索，比较检索结果与人工标注的 rule_id，
输出逐条结果和汇总指标。指标只代表当前小型样本集的表现，
不能当作通用行业结论。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..rag.retriever import Retriever

__all__ = [
    "RetrievalEvaluationError",
    "RetrievalCaseResult",
    "RetrievalEvaluationResult",
    "load_retrieval_dataset",
    "evaluate_retrieval",
]


class RetrievalEvaluationError(Exception):
    """评测集格式错误或评测参数非法时抛出。"""


class RetrievalCaseResult(BaseModel):
    """单条评测数据的检索结果。"""

    query: str
    expected_rule_ids: list[str]
    retrieved_rule_ids: list[str]
    hit: bool = Field(description="Top-K 是否至少命中一条标注规则")
    recall: float = Field(ge=0.0, le=1.0, description="命中数 / 标注总数")


class RetrievalEvaluationResult(BaseModel):
    """一次检索评测的汇总结果。"""

    k: int = Field(ge=1, description="本次评测使用的 Top-K")
    case_count: int = Field(ge=0)
    hit_at_k: float = Field(ge=0.0, le=1.0)
    recall_at_k: float = Field(ge=0.0, le=1.0)
    cases: list[RetrievalCaseResult]

    def summary(self) -> str:
        """给日志/报告用的一行摘要，附上样本量提醒。"""
        return (
            f"Hit@{self.k}={self.hit_at_k:.3f}, "
            f"Recall@{self.k}={self.recall_at_k:.3f}, "
            f"样本数={self.case_count}（小样本，不代表行业基准）"
        )


def load_retrieval_dataset(path: str | Path) -> list[dict[str, Any]]:
    """加载并校验固定评测集。

    文件格式：非空 JSON 数组，每项至少包含 query 和 expected_rule_ids。
    """
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        raise RetrievalEvaluationError(f"评测集文件不存在: {file_path}")

    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RetrievalEvaluationError(f"读取评测集失败: {exc}") from exc

    if not isinstance(data, list) or not data:
        raise RetrievalEvaluationError("评测集必须是非空 JSON 数组")

    cases: list[dict[str, Any]] = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise RetrievalEvaluationError(f"第 {index} 条评测数据必须是对象")

        query = item.get("query")
        expected = item.get("expected_rule_ids")
        if not isinstance(query, str) or not query.strip():
            raise RetrievalEvaluationError(f"第 {index} 条缺少有效的 query")
        if (
            not isinstance(expected, list)
            or not expected
            or not all(isinstance(rule_id, str) and rule_id for rule_id in expected)
        ):
            raise RetrievalEvaluationError(
                f"第 {index} 条 expected_rule_ids 必须是非空字符串数组"
            )

        # 去重但保持顺序，避免标注里重复 ID 影响 Recall 分母
        unique_expected = list(dict.fromkeys(expected))
        cases.append(
            {
                "query": query,
                "expected_rule_ids": unique_expected,
                "api_operation_id": item.get("api_operation_id"),
            }
        )
    return cases


def evaluate_retrieval(
    retriever: Retriever,
    dataset: list[dict[str, Any]],
    top_k: int | None = None,
) -> RetrievalEvaluationResult:
    """对评测集逐条检索，计算 Hit@K 和 Recall@K。"""
    if not dataset:
        raise RetrievalEvaluationError("评测集为空，无法计算指标")

    k = top_k if top_k is not None else retriever.top_k
    if k <= 0:
        raise RetrievalEvaluationError("top_k 必须大于 0")

    case_results: list[RetrievalCaseResult] = []
    for item in dataset:
        query = item["query"]
        expected = item["expected_rule_ids"]

        retrieved_rules = retriever.retrieve(query, top_k=k)
        retrieved_ids = [result.rule.rule_id for result in retrieved_rules]

        hit_ids = set(retrieved_ids) & set(expected)
        case_results.append(
            RetrievalCaseResult(
                query=query,
                expected_rule_ids=list(expected),
                retrieved_rule_ids=retrieved_ids,
                hit=bool(hit_ids),
                recall=len(hit_ids) / len(expected),
            )
        )

    case_count = len(case_results)
    return RetrievalEvaluationResult(
        k=k,
        case_count=case_count,
        hit_at_k=sum(1 for case in case_results if case.hit) / case_count,
        recall_at_k=sum(case.recall for case in case_results) / case_count,
        cases=case_results,
    )
