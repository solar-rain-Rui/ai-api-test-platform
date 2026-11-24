"""业务规则切分。

把 LoadedDocument 切成一条条语义相对完整的规则片段（BusinessRule）：
- 优先按 Markdown 标题、列表项、空行分段；
- 超长片段再按句子/长度拆分，并保留少量重叠；
- 每个片段带来源文件、章节、行号和稳定 rule_id。

设计目标是“一条规则一个 Chunk”，让后续 Embedding 检索能精确定位，
而不是把整篇文档硬切成固定长度、语义被打断的碎片。
"""

from __future__ import annotations

import re

from ..schemas import BusinessRule, make_rule_id
from .document_loader import LoadedDocument

__all__ = ["DEFAULT_MAX_CHARS", "DEFAULT_OVERLAP_CHARS", "chunk_document"]

# BGE-small-zh 的最大输入约 512 token；中文大致 1 字 1 token，
# 取 500 字留一点余量。80 字重叠约 16%，用来避免边界句子被切断后上下文丢失。
DEFAULT_MAX_CHARS = 500
DEFAULT_OVERLAP_CHARS = 80

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
_SENTENCE_ENDINGS = "。！？；.!?;"


def _iter_blocks(text: str):
    """按标题、列表项和空行把正文切成“块”。

    每次产出 (section, start_line, end_line, content)：
    - section：当前所在的 Markdown 章节标题（TXT 或没有标题时为 None）；
    - start_line / end_line：该块在原文中的 1-based 行号范围；
    - content：去掉列表符号、合并多行后的规则正文。

    列表项会单独成块；紧跟在列表项后面的非空行（通常是被换行拆开的
    同一条规则）会并入同一块，避免一条规则被拆成两半。
    """
    lines = text.split("\n")
    section: str | None = None
    buffer: list[str] = []
    buffer_start = 0

    def flush(end_line: int):
        nonlocal buffer
        if not buffer:
            return None
        # 把软换行拼成一行，并把多余空白压成单个空格
        content = " ".join(part.strip() for part in buffer)
        content = re.sub(r"\s+", " ", content).strip()
        block = (section, buffer_start, end_line, content)
        buffer = []
        return block

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()

        if not line:
            block = flush(line_number - 1)
            if block:
                yield block
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            block = flush(line_number - 1)
            if block:
                yield block
            section = heading.group(2).strip()
            continue

        list_item = _LIST_ITEM_RE.match(line)
        if list_item:
            block = flush(line_number - 1)
            if block:
                yield block
            buffer = [list_item.group(1)]
            buffer_start = line_number
            continue

        if not buffer:
            buffer_start = line_number
        buffer.append(line)

    block = flush(len(lines))
    if block:
        yield block


def _last_sentence_cut(text: str, start: int, end: int) -> int | None:
    """在 [start, end) 的后半段找最后一个句子结束符，返回切点下标。"""
    window = text[start:end]
    lower_bound = len(window) // 2
    for offset in range(len(window) - 1, lower_bound - 1, -1):
        if window[offset] in _SENTENCE_ENDINGS:
            return start + offset + 1
    return None


def _split_long_text(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """把超长文本切成多段，相邻段之间保留 overlap_chars 个字符的重叠。

    优先在句子结束符处切断，避免一句话被硬切成两半；
    只有实在找不到句号时，才按 max_chars 硬切。
    """
    chunks: list[str] = []
    start = 0
    length = len(text)

    while start < length:
        end = min(start + max_chars, length)

        if end < length:
            cut = _last_sentence_cut(text, start, end)
            if cut is not None:
                end = cut

        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= length:
            break

        # 下一段回退 overlap_chars，使边界附近的句子在前后的 Chunk 里都出现
        start = max(end - overlap_chars, start + 1)

    return chunks


def _locator(start_line: int, end_line: int) -> str:
    if start_line == end_line:
        return f"line {start_line}"
    return f"lines {start_line}-{end_line}"


def _make_rule(
    document: LoadedDocument,
    section: str | None,
    chunk_index: int,
    content: str,
    locator: str,
) -> BusinessRule:
    """用固定的 rule_id 生成规则，保证同一份资料重新切分时 ID 稳定。"""
    return BusinessRule(
        rule_id=make_rule_id(document.source_file, section, chunk_index, content),
        content=content,
        source_file=document.source_file,
        section=section,
        chunk_index=chunk_index,
        source_locator=locator,
        document_hash=document.document_hash,
    )


def chunk_document(
    document: LoadedDocument,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> list[BusinessRule]:
    """把文档切成 BusinessRule 列表。

    参数：
    - max_chars：单个 Chunk 的最大字符数；
    - overlap_chars：超长规则被拆分时，相邻 Chunk 的重叠字符数。
      只对“超过 max_chars 的单条规则”生效；不同规则之间不会重叠。

    chunk_index 在整个文档内从 0 连续编号，便于排序和定位。
    """
    if max_chars <= 0:
        raise ValueError("max_chars 必须大于 0")
    if not 0 <= overlap_chars < max_chars:
        raise ValueError("overlap_chars 必须满足 0 <= overlap_chars < max_chars")

    rules: list[BusinessRule] = []
    chunk_index = 0

    for section, start_line, end_line, content in _iter_blocks(document.text):
        if not content:
            continue

        if len(content) <= max_chars:
            rules.append(
                _make_rule(
                    document,
                    section,
                    chunk_index,
                    content,
                    _locator(start_line, end_line),
                )
            )
            chunk_index += 1
            continue

        parts = _split_long_text(content, max_chars, overlap_chars)
        total = len(parts)
        for part_number, part in enumerate(parts, start=1):
            locator = f"{_locator(start_line, end_line)} (part {part_number}/{total})"
            rules.append(
                _make_rule(document, section, chunk_index, part, locator)
            )
            chunk_index += 1

    return rules
