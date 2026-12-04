"""评估模块。

当前包含 RAG 检索评测（T08）；测试用例质量评估会在 T12 加入。
"""

from .retrieval_evaluator import (
    RetrievalCaseResult,
    RetrievalEvaluationError,
    RetrievalEvaluationResult,
    evaluate_retrieval,
    load_retrieval_dataset,
)

__all__ = [
    "RetrievalEvaluationError",
    "RetrievalCaseResult",
    "RetrievalEvaluationResult",
    "load_retrieval_dataset",
    "evaluate_retrieval",
]
