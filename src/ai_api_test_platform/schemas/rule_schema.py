"""业务规则与检索结果的数据模型。

业务规则来自 Markdown/TXT 资料，是本项目 RAG 知识库的唯一来源；
OpenAPI 的结构化事实不走这套模型（见 PROJECT_PLAN §6.1）。
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, Field


def make_rule_id(
    source_file: str,
    section: str | None,
    chunk_index: int,
    content: str,
) -> str:
    """生成稳定、可复现的规则 ID。

    做法：把“文件名 + 章节 + 片段序号 + 规则正文”拼起来做 SHA-256，
    取前 16 位十六进制，再加 rule_ 前缀。

    为什么不用随机 UUID？
    因为同一份资料重新切分时要得到同样的 ID，否则：
    - 检索评测集里人工标注的 expected_rule_ids 会对不上；
    - 重新索引后，新旧规则无法追踪。
    """
    raw = "\x1f".join(
        [
            source_file,
            section or "",
            str(chunk_index),
            content.strip(),
        ]
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"rule_{digest[:16]}"


class BusinessRule(BaseModel):
    """从业务资料中切分出来的一条规则。

    用途：
    - T04 负责切分并调用 make_rule_id 生成 rule_id；
    - T05/T06 负责向量化并写入 ChromaDB；
    - T07 检索后用 RetrievedRule 包装返回。
    """

    rule_id: str = Field(min_length=1, description="稳定规则 ID，由 make_rule_id 生成")
    content: str = Field(min_length=1, description="规则正文或最小语义片段")
    source_file: str = Field(min_length=1, description="来源文件名")
    section: str | None = Field(default=None, description="所属标题/章节")
    chunk_index: int = Field(ge=0, description="文件中的片段序号，从 0 开始")
    source_locator: str | None = Field(default=None, description="行号或章节等定位信息")
    document_hash: str = Field(
        min_length=1, description="来源文件内容哈希，用于识别文件变化"
    )


class RetrievedRule(BaseModel):
    """一次检索命中的规则，以及它的排名和距离。

    用途：
    - T07 检索后返回；
    - T10 用 rule_id/content 组装 Prompt；
    - T12 用 rule_id 校验用例引用是否真实存在。

    说明：distance 是向量库返回的原始距离值，不是概率、也不是
    百分制相似度，展示时不要改写成“相似度 90%”（见 PROJECT_PLAN §5.4）。
    """

    rule: BusinessRule = Field(description="命中的规则")
    rank: int = Field(ge=1, description="检索排名，从 1 开始")
    distance: float = Field(description="向量库返回的原始距离")
