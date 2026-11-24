"""业务规则文档加载。

负责把 Markdown/TXT 业务资料读成统一的 LoadedDocument：
- text：清理后的正文（保留标题/列表结构，供后续切分使用）；
- source_file：文件名，作为规则来源元数据；
- document_hash：正文哈希，用于判断文档是否变化、是否需要重建索引。

它只做“读文件 + 清理”，不做切分；切分由 rule_chunker 负责。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "DocumentLoadError",
    "LoadedDocument",
    "SUPPORTED_SUFFIXES",
    "clean_text",
    "load_document",
]

SUPPORTED_SUFFIXES = (".md", ".txt")


class DocumentLoadError(Exception):
    """文档不存在、类型不支持、为空或读取失败时抛出。"""


@dataclass(frozen=True)
class LoadedDocument:
    """一份加载并清理后的业务文档。"""

    source_file: str
    text: str
    document_hash: str


def clean_text(text: str) -> str:
    """清理正文中的无意义空白，同时保留 Markdown 结构。

    具体做四件事：
    1. 去掉文件开头的 BOM；
    2. 统一换行符为 \\n；
    3. 去掉每行行尾空白；
    4. 把 3 个以上连续空行压成一个空行，并去掉首尾空白。

    注意：不删除 # 和 - 等 Markdown 标记，因为后面的切分需要靠它们
    识别“章节标题”和“列表项”。
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    lines = [line.rstrip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _document_hash(text: str) -> str:
    """对清理后的正文算 SHA-256，用于识别文档是否变化。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_document(path: str | Path) -> LoadedDocument:
    """加载一个 .md/.txt 业务文档并返回 LoadedDocument。

    空文档（清理后没有内容）会被视为无效输入并报错，
    因为后续切分、建库都依赖至少一条规则。
    """
    file_path = Path(path).expanduser()

    if not file_path.is_file():
        raise DocumentLoadError(f"文档不存在: {file_path}")

    if file_path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise DocumentLoadError(
            f"不支持的文件类型: {file_path.suffix or '(无后缀)'}；"
            f"仅支持 {', '.join(SUPPORTED_SUFFIXES)}"
        )

    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise DocumentLoadError(f"读取文档失败: {file_path}: {exc}") from exc

    text = clean_text(raw_text)
    if not text:
        raise DocumentLoadError(f"文档为空或只包含空白字符: {file_path}")

    return LoadedDocument(
        source_file=file_path.name,
        text=text,
        document_hash=_document_hash(text),
    )
