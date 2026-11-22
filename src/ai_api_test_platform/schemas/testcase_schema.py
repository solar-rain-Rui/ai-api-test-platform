"""AI 生成的测试用例数据模型。

TestCase 是“生成阶段”的输出契约：T11 把模型返回的 JSON 解析成它，
T12 再逐项检查接口、参数、场景和依据是否合理。
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .api_schema import HttpMethod, require_leading_slash


class ScenarioType(str, Enum):
    """测试场景类型。

    这些取值同时用于 Prompt 约束（T10）和场景覆盖统计（T12），
    定义成枚举可以避免出现 "happy_path" 之类不一致的写法。
    """

    NORMAL = "normal"
    MISSING = "missing"
    INVALID_TYPE = "invalid_type"
    BOUNDARY = "boundary"
    BUSINESS_RULE = "business_rule"


class EvidenceStatus(str, Enum):
    """预期结果的依据状态。

    - supported：有 OpenAPI 约束或明确业务规则支持；
    - needs_confirmation：场景有价值，但资料没说明预期行为，需人工确认；
    - assumption：模型自己的假设，不能当作已确认规则。
    """

    SUPPORTED = "supported"
    NEEDS_CONFIRMATION = "needs_confirmation"
    ASSUMPTION = "assumption"


class TestCase(BaseModel):
    """一条结构化测试用例。

    用途：
    - T11 生成并校验；
    - T12 做质量评估；
    - T14 在页面上展示、导出 JSON。
    """

    # 类名以 Test 开头，pytest 会误把它当成测试类来收集；
    # 这个类属性显式告诉 pytest 跳过，避免无意义的 CollectionWarning。
    __test__ = False

    case_id: str = Field(min_length=1, description="用例 ID")
    title: str = Field(min_length=1, description="用例名称")
    endpoint: str = Field(min_length=1, description="接口路径，如 /api/users")
    method: HttpMethod = Field(description="HTTP 方法")
    scenario_type: ScenarioType = Field(description="场景类型")
    preconditions: list[str] = Field(default_factory=list, description="前置条件")
    request_data: dict[str, Any] = Field(
        default_factory=dict,
        description="请求参数或请求体",
    )
    expected_result: str = Field(min_length=1, description="预期结果描述")
    source_refs: list[str] = Field(
        default_factory=list,
        description="关联的 OpenAPI 来源或业务规则 ID",
    )
    # 默认取最保守的“待确认”：模型没说清楚时，宁可少声称有依据，
    # 也不要把猜测当成已确认事实（见 PROJECT_PLAN §5.5）。
    evidence_status: EvidenceStatus = Field(
        default=EvidenceStatus.NEEDS_CONFIRMATION,
        description="依据状态",
    )
    rationale: str = Field(min_length=1, description="设计该用例的原因")

    @field_validator("endpoint")
    @classmethod
    def _check_endpoint(cls, value: str) -> str:
        return require_leading_slash(value)
