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


# MinerU 有时把章、节、条输出为普通段落。只认行首的独立编号，避免把正文引用切开。
_NUMBER = r"[零〇一二三四五六七八九十百千万两0-9０-９]+"
_CHAPTER = re.compile(rf"第{_NUMBER}([编章节])")
_ARTICLE = rf"第{_NUMBER}条(?:之{_NUMBER})?(?=\s|$)"
# 转换后「第一章 总则」可能紧贴发布信息。下一段确为第一条时才恢复这个换行。
_JOINED_FIRST = re.compile(r"(?<=\S)(?=第一章[ \t　]+[^\n。；，！？]{1,30}\n\s*第一条\s)")
_OUTLINE = re.compile(
    rf"^[ \t]{{0,3}}(?:"
    rf"(?P<chapter>第{_NUMBER}[编章节](?:[ \t　]+[^\n。；，！？]{{1,60}})?)"
    rf"[ \t]*$|(?P<article>{_ARTICLE}))",
    re.M,
)


def _outline(text: str) -> Iterator[Block]:
    for block in blocks(text):
        # 同一章的条文可能混用标题和正文格式，统一为条号与原文，避免条号成为下条的父级。
        if block.kind == "heading" and re.match(_ARTICLE, heading(block)):
            block = Block("text", heading(block) + "\n")
        if block.kind != "text":
            yield block
            continue
        body = _JOINED_FIRST.sub("\n", block.text)
        pos = 0
        for match in _OUTLINE.finditer(body):
            if match.start() > pos:
                yield Block("text", body[pos : match.start()])
            if match["article"]:
                yield Block("article", match["article"])
            else:
                yield Block("heading", match["chapter"])
            pos = match.end()
        if pos < len(body):
            yield Block("text", body[pos:])


@dataclass
class _Section:
    title: str
    parent: str
    content: str
    # 父标题在源文件中的位置和当前层级。即使不同章同名，也不会合并。
    siblings: tuple[int, int] | None = None
    label: str = ""
    kind: str = "text"
    summary: str = ""
    path: tuple[tuple[int, str], ...] = ()
    article: int | None = None
    origins: tuple[int, ...] = ()

    def labeled(self) -> str:
        return f"{self.label}\n{self.content}" if self.label else self.content


def _sections(text: str, file_title: str) -> Iterator[_Section]:
    parts = list(_outline(text))
    stack: dict[int, tuple[int, str]] = {}
    levels: dict[str, int] = {}
    pending = []
    title, parent, label = file_title, "", ""
    siblings = None
    article = None

    def flush():
        content = "".join(pending).strip()
        pending.clear()
        if content:
            yield _Section(
                title, parent, content, siblings, label, path=tuple(stack.values()), article=article
            )

    for i, block in enumerate(parts):
        if block.kind == "heading":
            yield from flush()
            article = None
            title = heading(block)
            chapter = _CHAPTER.match(title)
            level = block.level
            if chapter:
                # 缺失 # 时优先沿用前面同类标题的层级。
                unit = chapter[1]
                level = level or levels.get(unit, max(stack, default=0) + 1)
                levels[unit] = level
            stack = {n: item for n, item in stack.items() if n < level}
            parent_id, parent = stack[max(stack)] if stack else (-1, "")
            stack[level] = (i, title)
            siblings = None if chapter else (parent_id, level)
            label = block.text.strip()
        elif block.kind == "article":
            yield from flush()
            article = i
            parent_id, parent = stack[max(stack)] if stack else (-1, "")
            title, label = block.text, ""
            siblings = (parent_id, 0)
            pending.append(block.text)  # 条号属于原文，合并时也要保留。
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
            yield from flush()
            yield _Section(
                title,
                parent,
                block.text.strip(),
                kind=block.kind,
                summary=summary,
                path=tuple(stack.values()),
                article=article,
            )
        else:
            pending.append(block.text)
    yield from flush()


def _join(left: _Section, right: _Section) -> _Section | None:
    if left.siblings is None or left.siblings != right.siblings:
        return None
    if len(left.content) + len(right.content) + 2 > settings.chunk.max_size:
        return None
    content = left.labeled() + "\n\n" + right.labeled()
    title = f"{left.title}、{right.title}"
    if len(content) > settings.chunk.max_size or len(title.encode()) > 4096:
        return None
    return _Section(
        title, left.parent, content, left.siblings, origins=left.origins + right.origins
    )


def _merge_small(sections: list[_Section]) -> Iterator[_Section]:
    """短节优先向后合并，末尾或下节放不下时再尝试向前合并。"""
    minimum = settings.chunk.min_size
    previous = None
    i = 0
    while i < len(sections):
        current = sections[i]
        i += 1
        while len(current.content) < minimum and i < len(sections):
            merged = _join(current, sections[i])
            if not merged:
                break
            current = merged
            i += 1
        if previous and len(current.content) < minimum:
            merged = _join(previous, current)
            if merged:
                previous = merged
                continue
        if previous:
            yield previous
        previous = current
    if previous:
        yield previous


def _split(text: str) -> Iterator[str]:
    """只在超长小节内切分，优先保留完整段落、句子，并为末块预留空间。"""
    cfg = settings.chunk
    start = 0
    while len(text) - start > cfg.max_size:
        left = start + max(cfg.min_size, cfg.overlap + 1)
        limit = min(start + cfg.max_size, max(left, len(text) + cfg.overlap - cfg.min_size))
        end = limit
        for sep in cfg.separators:
            if not sep:
                continue
            index = text.rfind(sep, max(start, left - len(sep)), limit)
            # 金融文本中的利率和金额常有小数点。
            while (
                sep == "."
                and index > start
                and text[index - 1].isdigit()
                and text[index + 1].isdigit()
            ):
                index = text.rfind(sep, left - 1, index)
            if index >= 0:
                end = index + len(sep)
                break
        if segment := text[start:end].strip():
            yield segment
        start = end - cfg.overlap
    if tail := text[start:].strip():
        yield tail


@dataclass
class SectionLink:
    path: tuple[tuple[int, str], ...]
    article: int | None
    title: str
    text: str
    chunks: list[int]


def chunk_markdown(
    text: str, file_title: str, *, links: list[SectionLink] | None = None
) -> list[dict]:
    cfg = settings.chunk
    if not (0 < cfg.min_size <= cfg.max_size and 0 <= cfg.overlap < cfg.max_size):
        raise ValueError("切块配置要求 0 < min_size ≤ max_size，0 ≤ overlap < max_size")
    chunks = []
    sections = list(_sections(text, file_title))
    if links is not None:
        for item in sections:
            item.origins = (len(links),)
            links.append(
                SectionLink(
                    item.path,
                    item.article,
                    item.title,
                    item.content if item.kind == "text" else "",
                    [],
                )
            )
    for section in _merge_small(sections):
        segments = _split(section.content) if section.kind == "text" else [section.content]
        for content in segments:
            # 合并后不超过上限，拆分只可能作用于单一原始小节。
            if links is not None:
                for index in section.origins:
                    links[index].chunks.append(len(chunks))
            chunks.append(
                {
                    "title": section.title,
                    "parent_title": section.parent,
                    "chunk_index": len(chunks),
                    "content": content,
                    "kind": section.kind,
                    "vector_text": section.summary or content,
                }
            )
    if not chunks:
        raise ValueError("文档没有可入库的正文")
    return chunks
