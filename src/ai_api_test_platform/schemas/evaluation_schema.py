"""测试用例质量评估报告的数据模型。

第一版采用确定性规则检查（接口、参数、场景、引用、未知行为），
不依赖另一个 LLM 打分（见 PROJECT_PLAN §8）。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from .testcase_schema import ScenarioType


class CheckResult(str, Enum):
    """单个检查项的结果。"""

    PASS = "pass"
    FAIL = "fail"
    WARNING = "warning"
    NOT_APPLICABLE = "not_applicable"


class OverallStatus(str, Enum):
    """整份评估报告的结论。"""

    PASS = "pass"
    FAIL = "fail"
    WARNING = "warning"


class EvaluationCheck(BaseModel):
    """一条分项检查结果。

    T12 每发现一个问题就生成一条；展示或导出时可按 case_id 归组。
    """

    check_name: str = Field(min_length=1, description="检查项名称")
    result: CheckResult = Field(description="通过/失败/警告/不适用")
    message: str = Field(default="", description="具体说明")
    case_id: str | None = Field(default=None, description="关联的用例 ID")
    related_refs: list[str] = Field(
        default_factory=list,
        description="相关来源 ID（OpenAPI source_ref 或 rule_id）",
    )


class ScenarioCoverage(BaseModel):
    """场景覆盖统计。"""

    covered: list[ScenarioType] = Field(default_factory=list, description="已覆盖的场景")
    missing: list[ScenarioType] = Field(default_factory=list, description="缺失的场景")
    not_applicable: list[ScenarioType] = Field(
        default_factory=list,
        description="对该接口不适用的场景",
    )


class EvidenceSummary(BaseModel):
    """按依据状态统计的用例数量。"""

    supported: int = Field(default=0, ge=0, description="有明确依据的用例数")
    needs_confirmation: int = Field(default=0, ge=0, description="待确认的用例数")
    assumption: int = Field(default=0, ge=0, description="假设类用例数")


class EvaluationReport(BaseModel):
    """一次质量评估的完整报告。

    T12 产出，T14 展示，JSON 导出时也用它。
    第一版优先展示分项检查与覆盖统计，不急着算一个“AI 质量总分”。
    """

    case_count: int = Field(ge=0, description="被评估的用例数量")
    checks: list[EvaluationCheck] = Field(
        default_factory=list, description="分项检查结果"
    )
    scenario_coverage: ScenarioCoverage = Field(
        default_factory=ScenarioCoverage,
        description="场景覆盖情况",
    )
    evidence_summary: EvidenceSummary = Field(
        default_factory=EvidenceSummary,
        description="依据状态统计",
    )
    warnings: list[str] = Field(default_factory=list, description="整体警告信息")
    overall_status: OverallStatus = Field(description="整体结论")
