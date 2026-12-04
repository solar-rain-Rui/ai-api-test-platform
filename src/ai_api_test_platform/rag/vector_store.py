"""ChromaDB 本地向量存储（写入 + 原始查询）。

只负责「规则 -> 向量库」的存取：
- 把 BusinessRule 的正文、向量和来源元数据写入 Chroma；
- 通过稳定 rule_id 做 upsert，避免重复索引；
- 提供原始查询结果，交给 retriever 组装 RetrievedRule。

Query 文本怎么构造、RetrievedRule 怎么组装，不放在这里。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import get_config
from ..schemas import BusinessRule

__all__ = ["VectorStore", "VectorStoreError", "DEFAULT_COLLECTION_NAME"]

DEFAULT_COLLECTION_NAME = "business_rules"


class VectorStoreError(Exception):
    """向量库初始化、写入、删除或查询失败时抛出。"""


class VectorStore:
    """基于 ChromaDB 的本地持久化向量存储。"""

    def __init__(
        self,
        persist_dir: str | Path | None = None,
        collection_name: str = DEFAULT_COLLECTION_NAME,
        client: Any | None = None,
    ) -> None:
        self.collection_name = collection_name

        if client is not None:
            # 测试可以注入 EphemeralClient，避免读写磁盘
            self._client = client
        else:
            try:
                import chromadb
                from chromadb.config import Settings
            except ImportError as exc:
                raise VectorStoreError(
                    "未安装 chromadb，请先执行 pip install -e '.[rag]'"
                ) from exc

            directory = (
                Path(persist_dir)
                if persist_dir is not None
                else get_config().chroma_persist_dir
            )
            directory.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(directory),
                settings=Settings(anonymized_telemetry=False),
            )

        try:
            self._collection = self._client.get_or_create_collection(
                name=collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as exc:
            raise VectorStoreError(f"创建/获取 collection 失败: {exc}") from exc

    @staticmethod
    def _metadata(rule: BusinessRule) -> dict[str, Any]:
        # Chroma 的 metadata 不支持 None，用空字符串表示“没有”
        return {
            "rule_id": rule.rule_id,
            "source_file": rule.source_file,
            "section": rule.section or "",
            "chunk_index": rule.chunk_index,
            "source_locator": rule.source_locator or "",
            "document_hash": rule.document_hash,
        }

    def upsert_rules(
        self,
        rules: list[BusinessRule],
        embeddings: list[list[float]],
    ) -> int:
        """写入或更新规则；相同 rule_id 会覆盖，不会产生重复记录。"""
        if len(rules) != len(embeddings):
            raise VectorStoreError("rules 与 embeddings 的数量必须一致")
        if not rules:
            return 0

        ids = [rule.rule_id for rule in rules]
        documents = [rule.content for rule in rules]
        metadatas = [self._metadata(rule) for rule in rules]

        try:
            self._collection.upsert(
                ids=ids,
                documents=documents,
                metadatas=metadatas,
                embeddings=embeddings,
            )
        except Exception as exc:
            raise VectorStoreError(f"写入向量库失败: {exc}") from exc
        return len(rules)

    def query(
        self,
        query_embedding: list[float],
        top_k: int = 3,
    ) -> list[dict[str, Any]]:
        """按向量相似度查询 Top-K，返回原始记录（未组装成 RetrievedRule）。"""
        if top_k <= 0:
            raise VectorStoreError("top_k 必须大于 0")
        if self._collection.count() == 0:
            return []

        try:
            result = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            raise VectorStoreError(f"查询向量库失败: {exc}") from exc

        ids = result.get("ids", [[]])[0]
        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]

        records: list[dict[str, Any]] = []
        for index, rule_id in enumerate(ids):
            records.append(
                {
                    "rule_id": rule_id,
                    "content": documents[index] if index < len(documents) else "",
                    "metadata": metadatas[index] if index < len(metadatas) else {},
                    "distance": (
                        float(distances[index]) if index < len(distances) else 0.0
                    ),
                }
            )
        return records

    def count(self) -> int:
        """当前 collection 中的规则数量。"""
        return self._collection.count()

    def delete_by_document_hash(self, document_hash: str) -> None:
        """删除某个来源文档的全部规则，用于文档更新后的重建。"""
        try:
            self._collection.delete(where={"document_hash": document_hash})
        except Exception as exc:
            raise VectorStoreError(f"按文档哈希删除失败: {exc}") from exc
