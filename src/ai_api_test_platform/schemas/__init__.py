"""数据模型统一导出。

其他模块建议从这里导入，例如：

    from ai_api_test_platform.schemas import ApiOperation, TestCase

这样模型内部拆在哪个文件可以调整，而不影响调用方。
"""

from .api_schema import ApiOperation, ApiParameter, HttpMethod, ParameterLocation
from .evaluation_schema import (
    CheckResult,
    EvaluationCheck,
    EvaluationReport,
    EvidenceSummary,
    OverallStatus,
    ScenarioCoverage,
)
from .rule_schema import BusinessRule, RetrievedRule, make_rule_id
from .testcase_schema import EvidenceStatus, ScenarioType, TestCase

__all__ = [
    "ApiOperation",
    "ApiParameter",
    "HttpMethod",
    "ParameterLocation",
    "BusinessRule",
    "RetrievedRule",
    "make_rule_id",
    "TestCase",
    "ScenarioType",
    "EvidenceStatus",
    "EvaluationReport",
    "EvaluationCheck",
    "CheckResult",
    "ScenarioCoverage",
    "EvidenceSummary",
    "OverallStatus",
]
