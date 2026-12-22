"""由切块前的层级与切块后的序号生成结构图，不复制原文或向量。"""

import re
from collections import defaultdict
from dataclasses import dataclass

from api.services.markdown import _NUMBER, SectionLink

DOMAINS = {"banking": "银行", "securities": "证券", "insurance": "保险"}
_ARTICLE_NO = rf"{_NUMBER}条(?:之{_NUMBER})?"
_REFERENCE = re.compile(
    rf"第(?P<first>{_ARTICLE_NO})"
    rf"(?:\s*(?:至|到|[-—–－~～]{{1,2}})\s*第?(?P<last>{_ARTICLE_NO}))?"
)
_FOREIGN = re.compile(r"》|其他法律|该法|该条例|该办法")
_LOCAL = re.compile(r"本(?:法|办法|条例|规定|规则|细则|指引|准则)")


@dataclass
class Structure:
    document: dict
    nodes: list[dict]
    edges: list[dict]


def chunk_key(doc_id: str, import_id: str, index: int) -> str:
    return f"{doc_id}:{import_id}:{index}"


def _references(text: str, titles: list[str], positions: dict[str, int]):
    """仅解析同文条号。遇到外部书名后，直到下一句或显式「本法」才恢复。"""
    for sentence in re.split(r"[。；;\n]", re.sub(r"```.*?```", "", text, flags=re.S)):
        for match in _REFERENCE.finditer(sentence):
            prefix = sentence[: match.start()]
            if _FOREIGN.search(_LOCAL.split(prefix)[-1]) or prefix.rfind("《") > prefix.rfind("》"):
                continue
            first = "第" + match["first"]
            yield first
            if match["last"]:
                last = "第" + match["last"]
                # 只沿原文中唯一且正序的端点展开，保留「条之一」，不猜测缺失条号。
                if first in positions and last in positions:
                    yield from titles[positions[first] + 1 : positions[last]]
                yield last


def build_structure(
    doc_id: str, import_id: str, file_name: str, domain: str, links: list[SectionLink], count: int
) -> Structure:
    prefix = f"{doc_id}:{import_id}"
    document = dict(
        key=f"doc:{doc_id}",
        title=file_name,
        kind="Document",
        domain=domain,
        doc_id=doc_id,
        import_id=import_id,
        file_name=file_name,
        position=0,
    )
    nodes = {}
    edges = {}
    articles = defaultdict(list)
    bodies = defaultdict(list)
    previous = None
    covered = set()

    def connect(start, rel, end):
        edges[start, rel, end] = {"start": start, "rel": rel, "end": end}

    def create(key, kind, title, position):
        nodes[key] = {**document, "key": key, "kind": kind, "title": title, "position": position}

    connect("domain:" + domain, "CONTAINS", document["key"])
    for link in links:
        parent = document["key"]
        for pos, title in link.path:
            key = f"{prefix}:h{pos}"
            if key not in nodes:
                create(key, "Chapter", title, pos)
                connect(parent, "CONTAINS", key)
            parent = key
        if link.article is not None:
            key = f"{prefix}:a{link.article}"
            if key not in nodes:
                create(key, "Article", link.title, link.article)
                connect(parent, "CONTAINS", key)
                articles[link.title].append(key)
                if previous:
                    connect(previous, "NEXT", key)
                previous = key
            bodies[key].append(link.text)
            parent = key
        for index in link.chunks:
            covered.add(index)
            key = chunk_key(doc_id, import_id, index)
            create(key, "Chunk", f"文本块 {index + 1}", index)
            connect(parent, "HAS_CHUNK", key)

    if domain not in DOMAINS or not count or covered != set(range(count)):
        raise ValueError("结构与原文块不一致")
    titles = [nodes[key]["title"] for key in bodies]
    positions = {t: i for i, t in enumerate(titles) if len(articles[t]) == 1}
    for start, parts in bodies.items():
        for number in _references("\n".join(parts), titles, positions):
            matches = articles.get(number, [])
            if len(matches) == 1 and start != matches[0]:
                connect(start, "REFERENCES", matches[0])
    return Structure(document, list(nodes.values()), list(edges.values()))
