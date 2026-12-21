"""识别 Markdown 结构，保留原始表格、图片和摘要，按小节切块。"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from markdown_it import MarkdownIt

from api.core.config import settings

_PARSER = MarkdownIt("commonmark").enable("table")
_HTML_TABLE = re.compile(r"<table\b[^>]*>.*?</table\s*>", re.I | re.S)
_IMAGE = re.compile(
    r"!\[([^\]\n]*)\]\(\s*(?:<([^>\n]+)>|([^\s()]+))"
    r"""(?:\s+["'][^"\n]*["'])?\s*\)"""
)


@dataclass
class Block:
    kind: str
    text: str
    level: int = 0


def blocks(text: str) -> Iterator[Block]:
    """按源行定位表格和标题，代码块内的示例不触发媒体处理。"""
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    spans = []
    kinds = {
        "table_open": "table",
        "heading_open": "heading",
        "fence": "code",
        "code_block": "code",
    }
    for token in _PARSER.parse(text):
        if not token.map or token.type not in kinds or token.level != 0:
            continue
        start, end = token.map
        level = int(token.tag[1:]) if token.type == "heading_open" else 0
        spans.append((offsets[start], offsets[end], kinds[token.type], level))
    for match in _HTML_TABLE.finditer(text):
        spans.append((*match.span(), "table", 0))
    cursor = 0
    for start, end, kind, level in sorted(spans):
        if start < cursor:
            continue
        if start > cursor:
            yield from _inline(text[cursor:start])
        yield Block(kind, text[start:end], level)
        cursor = end
    yield from _inline(text[cursor:])


def _inline(text: str) -> Iterator[Block]:
    pos = 0
    for match in _IMAGE.finditer(text):
        yield Block("text", text[pos : match.start()])
        yield Block("image", match.group())
        pos = match.end()
    if pos < len(text):
        yield Block("text", text[pos:])


def image_parts(markup: str) -> tuple[str, str]:
    match = _IMAGE.fullmatch(markup)
    return match[1], match[2] or match[3]


def heading(block: Block) -> str:
    return block.text.strip().splitlines()[0].strip("# \t")


def _split(text: str) -> Iterator[str]:
    """优先使用配置中靠前的分隔符，找不到时按字符截断，末块过短则尽量均分。"""
    cfg = settings.chunk
    start = 0
    while len(text) - start > cfg.max_size:
        limit = start + cfg.max_size
        left = start + max(cfg.min_size, cfg.overlap + 1)
        end = limit
        for sep in cfg.separators:
            if sep and (index := text.rfind(sep, left, limit)) >= 0:
                end = index + len(sep)
                break
        if len(text) - end + cfg.overlap < cfg.min_size:
            end = max(left, len(text) + cfg.overlap - cfg.min_size)
        yield text[start:end].strip()
        start = end - cfg.overlap
    yield text[start:].strip()


def chunk_markdown(text: str, file_title: str) -> list[dict]:
    cfg = settings.chunk
    if not (0 < cfg.min_size <= cfg.max_size and 0 <= cfg.overlap < cfg.max_size):
        raise ValueError("切块配置要求 0 < min_size ≤ max_size，0 ≤ overlap < max_size")
    parts = list(blocks(text))
    chunks = []
    parents = {}
    pending = []

    def add(content: str, kind: str, vector_text: str = ""):
        titles = list(parents.values())
        if content.strip():
            chunks.append(
                {
                    "title": titles[-1] if titles else file_title,
                    "parent_title": titles[-2] if len(titles) >= 2 else "",
                    "chunk_index": len(chunks),
                    "content": content.strip(),
                    "kind": kind,
                    "vector_text": vector_text or content.strip(),
                }
            )

    def flush():
        for segment in _split("".join(pending).strip()):
            add(segment, "text")
        pending.clear()

    for i, block in enumerate(parts):
        if block.kind == "heading":
            flush()
            parents = {n: title for n, title in parents.items() if n < block.level}
            parents[block.level] = heading(block)
        elif block.kind in ("image", "table"):
            summary = ""
            if block.kind == "table" and pending:
                match = re.search(r"(?m)^> 表格摘要：([^\n]+)\s*\Z", pending[-1])
                if match:
                    summary = match[1]
                    pending[-1] = pending[-1][: match.start()]
                    block.text = match[0] + block.text
            if block.kind == "image" and i + 1 < len(parts):
                after = parts[i + 1]
                match = re.match(r"\s*> 图片摘要：([^\n]+)", after.text)
                if match:
                    summary = match[1]
                    block.text += match[0]
                    after.text = after.text[match.end() :]
            flush()
            add(block.text, block.kind, summary)
        else:
            pending.append(block.text)
    flush()
    if not chunks:
        raise ValueError("文档没有可入库的正文")
    return chunks
