"""结构化切块：保留标题路径与页码，按句切分并带重叠。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.loader import Block

_SENT_SPLIT = re.compile(r"(?<=[。！？；!?;\n])")


@dataclass
class Chunk:
    content: str
    heading: str = ""
    page_no: int = 0
    tokens: int = 0


def estimate_tokens(text: str) -> int:
    """中文按字、英文按 0.35 词估算，足够用于展示与成本预估。"""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return int(cjk + (len(text) - cjk) * 0.35)


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    sentences = [s for s in _SENT_SPLIT.split(text) if s.strip()]
    if not sentences:
        return [text]
    out: list[str] = []
    buf = ""
    for sent in sentences:
        if len(buf) + len(sent) <= size:
            buf += sent
            continue
        if buf.strip():
            out.append(buf.strip())
            tail = buf[-overlap:] if overlap else ""
            buf = tail + sent
        else:
            # 单句超长，硬切
            for i in range(0, len(sent), size):
                piece = sent[i : i + size]
                if piece.strip():
                    out.append(piece.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out


def split_blocks(blocks: list[Block], size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    buffer_text = ""
    buffer_heading = ""
    buffer_page = 0

    def flush() -> None:
        nonlocal buffer_text, buffer_heading, buffer_page
        if buffer_text.strip():
            chunks.append(
                Chunk(
                    content=buffer_text.strip(),
                    heading=buffer_heading,
                    page_no=buffer_page,
                    tokens=estimate_tokens(buffer_text),
                )
            )
        buffer_text = ""

    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        # 同一标题下的小段落先合并，避免碎片化
        if block.heading == buffer_heading and len(buffer_text) + len(text) + 1 <= size:
            buffer_text = f"{buffer_text}\n{text}" if buffer_text else text
            continue
        flush()
        buffer_heading = block.heading
        buffer_page = block.page_no

        if len(text) <= size:
            buffer_text = text
            continue
        for piece in _split_long(text, size, overlap):
            chunks.append(
                Chunk(
                    content=piece,
                    heading=block.heading,
                    page_no=block.page_no,
                    tokens=estimate_tokens(piece),
                )
            )
    flush()

    # 丢弃过短且无标题的噪声块
    return [c for c in chunks if len(c.content) >= 12 or c.heading]
