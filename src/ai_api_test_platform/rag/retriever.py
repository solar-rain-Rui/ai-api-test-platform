"""业务规则检索。

流程：
1. build_query 把 ApiOperation 拼成一段可读的检索文本；
2. Embedding 把 Query 编码成向量；
3. VectorStore 返回 Top-K 原始记录；
4. 这里把记录还原成 BusinessRule，并包装成带 rank / distance 的 RetrievedRule。
"""

from __future__ import annotations

from typing import Any

from ..config import get_config
from ..schemas import ApiOperation, BusinessRule, RetrievedRule
from .embedding_service import BaseEmbedding
from .vector_store import VectorStore

__all__ = ["Retriever", "RetrieverError", "build_query"]


class RetrieverError(Exception):
    """检索参数非法，或向量库返回的元数据不完整时抛出。"""


def _extract_body_fields(operation: ApiOperation) -> list[tuple[str, dict[str, Any]]]:
    """从 request_body 摘要中取出顶层字段（只做展示，不做递归展开）。"""
    body = operation.request_body or {}
    content = body.get("content") or {}
    if not isinstance(content, dict) or not content:
        return []

    # V1 的示例都用 application/json，取第一个 content type 即可
    first_media = next(iter(content.values()))
    schema = first_media if isinstance(first_media, dict) else {}
    properties = schema.get("properties") or {}
    if not isinstance(properties, dict):
        return []

    return [
        (str(name), value if isinstance(value, dict) else {})
        for name, value in properties.items()
    ]


def build_query(operation: ApiOperation) -> str:
    """把接口信息拼成一段适合做向量检索的文本。

    只放入语义信息（路径、方法、摘要、描述、参数和请求体字段说明），
    不把 OpenAPI 的所有结构化约束都塞进来；那些事实会由生成模块
    直接读取 ApiOperation 使用。
    """
    lines = [f"{operation.method.value} {operation.path}"]

    if operation.summary:
        lines.append(f"摘要: {operation.summary}")
    if operation.description:
        lines.append(f"描述: {operation.description}")

    if operation.parameters:
        lines.append("参数:")
        for param in operation.parameters:
            parts = [f"- {param.name} ({param.location.value}"]
            if param.data_type:
                parts.append(f", {param.data_type}")
            parts.append(")")
            line = "".join(parts)
            if param.description:
                line += f": {param.description}"
            lines.append(line)

    body_fields = _extract_body_fields(operation)
    if body_fields:
        lines.append("请求体字段:")
        for name, schema in body_fields:
            line = f"- {name}"
            data_type = schema.get("type")
            if data_type:
                line += f" ({data_type})"
            description = schema.get("description")
            if description:
                line += f": {description}"
            lines.append(line)

    return "\n".join(lines)


class Retriever:
    """把 Embedding 和 VectorStore 组合成 Top-K 规则检索器。"""

    def __init__(
        self,
        embedding: BaseEmbedding,
        store: VectorStore,
        top_k: int | None = None,
    ) -> None:
        self._embedding = embedding
        self._store = store
        self._top_k = top_k if top_k is not None else get_config().rag_top_k
        if self._top_k <= 0:
            raise RetrieverError("top_k 必须大于 0")

    @property
    def top_k(self) -> int:
        return self._top_k

    def retrieve(self, query: str, top_k: int | None = None) -> list[RetrievedRule]:
        """按查询文本检索 Top-K 规则；空库返回空列表，不编造规则。"""
        if not isinstance(query, str) or not query.strip():
            raise RetrieverError("检索 query 不能为空")

        k = top_k if top_k is not None else self._top_k
        if k <= 0:
            raise RetrieverError("top_k 必须大于 0")

        query_vector = self._embedding.embed_one(query)
        records = self._store.query(query_vector, k)

        return [
            self._to_retrieved_rule(record, rank)
            for rank, record in enumerate(records, start=1)
        ]

    def retrieve_for_operation(
        self,
        operation: ApiOperation,
        top_k: int | None = None,
    ) -> list[RetrievedRule]:
        """根据 ApiOperation 自动构造 Query 并检索。"""
        return self.retrieve(build_query(operation), top_k)

    @staticmethod
    def _to_retrieved_rule(record: dict[str, Any], rank: int) -> RetrievedRule:
        metadata = record.get("metadata") or {}
        try:
            rule = BusinessRule(
                rule_id=metadata["rule_id"],
                content=record["content"],
                source_file=metadata["source_file"],
                section=metadata.get("section") or None,
                chunk_index=int(metadata["chunk_index"]),
                source_locator=metadata.get("source_locator") or None,
                document_hash=metadata["document_hash"],
            )
            distance = float(record["distance"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RetrieverError(f"向量库返回的规则元数据不完整: {exc}") from exc

        return RetrievedRule(rule=rule, rank=rank, distance=distance)
