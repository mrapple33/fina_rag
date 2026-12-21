"""离线检查黄金问答与导入文档的对应关系，可用 --show I20 查看题目与原文。"""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MD = HERE.parents[1] / "data/uploads/md"
ARTICLE = re.compile(r"^(?:#+\s*)?(第[一二三四五六七八九十百零]+条)")
DOMAINS = {"B": "银行", "S": "证券", "I": "保险"}


def read_rows(name):
    lines = (HERE / name).read_text(encoding="utf-8").splitlines()
    if not lines:
        raise ValueError(f"{name} 为空")
    return [json.loads(line) for line in lines]


def lookup(root, source, cache):
    name = source["file"]
    start, end = source["lines"]
    if name not in cache:
        for path in root.glob("*/*.enriched.md"):
            if path.name != name:
                continue
            lines = path.read_text(encoding="utf-8").splitlines()
            if not 1 <= start <= end <= len(lines):
                continue
            if digest(lines[start - 1 : end]) == source["sha256"]:
                cache[name] = lines
                break
        else:
            raise ValueError(f"找不到匹配原文 {name} 第 {start}–{end} 行，请核对导入版本")
    lines = cache[name]
    excerpt = lines[start - 1 : end]
    if not 1 <= start <= end <= len(lines) or digest(excerpt) != source["sha256"]:
        raise ValueError(f"{name} 第 {start}–{end} 行内容不匹配")

    articles = []
    current = None
    for number, line in enumerate(lines[:end], 1):
        if match := ARTICLE.match(line):
            current = match[1]
        if number >= start and line.strip() and current not in articles:
            articles.append(current)
    if articles != source["articles"]:
        raise ValueError(f"{name} 第 {start}–{end} 行条号不匹配")
    return "\n".join(excerpt)


def digest(lines):
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def verify(root, show):
    questions = set()
    ids = set()
    docs = {}
    kinds = Counter()
    domains = Counter()
    passages = 0
    data = read_rows("golden.jsonl")
    index = read_rows("sources.jsonl")
    for number, (row, meta) in enumerate(zip(data, index, strict=True), 1):
        if set(row) != {"question", "ground_truth"} or any(
            not isinstance(s, str) or not s.strip() or s.strip() != s for s in row.values()
        ):
            raise ValueError(f"第 {number} 行问答字段不合法")
        q = row["question"]
        key = re.sub(r"\s+", "", q)
        code = meta["id"]
        if key in questions or code in ids or meta["question"] != q:
            raise ValueError(f"第 {number} 行题目重复或与索引不对应")
        questions.add(key)
        ids.add(code)
        kinds[meta["type"]] += 1
        domains[DOMAINS[code[0]]] += 1
        files = {s["file"] for s in meta["sources"]}
        if not files or (len(files) > 1) != (meta["type"] == "跨文档"):
            raise ValueError(f"{code} 来源数量与题型不匹配")
        if show == code:
            print(code, q, "\n", row["ground_truth"])
        for src in meta["sources"]:
            passage = lookup(root, src, docs)
            passages += 1
            if show == code:
                print(f"\n{src['file']} {'、'.join(src['articles'])} 行号 {src['lines']}")
                print(passage)

    expected = {f"{prefix}{i:02}" for prefix in DOMAINS for i in range(1, 11)}
    if ids != expected:
        raise ValueError(f"本版题目编号有缺失或多余项 {sorted(ids ^ expected)}")
    if show and show not in ids:
        raise ValueError(f"没有编号 {show}")
    print(f"通过，共 {len(data)} 道题，涉及 {len(docs)} 份文档、{passages} 处原文")
    print(dict(domains), dict(kinds))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--md-root", type=Path, default=DEFAULT_MD, help="导入后的 md 目录")
    parser.add_argument("--show", type=str.upper, help="同时打印指定题目、答案与原文")
    args = parser.parse_args()
    try:
        verify(args.md_root, args.show)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
