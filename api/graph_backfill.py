"""从现有 Milvus 与 enriched.md 构建图谱。默认只核对，不写库。"""

import argparse
import json
import re
from contextlib import closing
from pathlib import Path

from pymilvus import MilvusClient

from api.core.config import settings
from api.services import graph_store
from api.services.graph_structure import build_structure
from api.services.markdown import blocks, chunk_markdown, heading


class Mismatch(ValueError):
    """可安全展示的核对失败原因。"""


def snapshot(client, batch):
    if not re.fullmatch(r"t-[a-f0-9]{32}", batch):
        raise Mismatch("导入批次格式无效")
    it = client.query_iterator(
        collection_name=settings.milvus.collection,
        filter=f'import_id == "{batch}"',
        output_fields=[
            "doc_id",
            "import_id",
            "file_name",
            "domain",
            "chunk_index",
            "title",
            "parent_title",
            "content",
            "kind",
        ],
        batch_size=200,
        timeout=30,
        consistency_level="Strong",
    )
    with closing(it):
        rows = []
        while part := it.next():
            rows.extend(part)
    return sorted(rows, key=lambda r: r["chunk_index"])


def _legacy_segments(body):
    """复现 a33d2cb 的分隔符优先级、尾段调整与重叠长度。"""
    cfg = settings.chunk
    start = 0
    while len(body) - start > cfg.max_size:
        limit = start + cfg.max_size
        left = start + max(cfg.min_size, cfg.overlap + 1)
        end = limit
        for sep in cfg.separators:
            if sep and (index := body.rfind(sep, left, limit)) >= 0:
                end = index + len(sep)
                break
        if len(body) - end + cfg.overlap < cfg.min_size:
            end = max(left, len(body) + cfg.overlap - cfg.min_size)
        yield body[start:end].strip()
        start = end - cfg.overlap
    yield body[start:].strip()


def _legacy_chunks(text, file_title, links):
    """旧版纯文本按 Markdown 标题切分。仅在原文中能唯一定位时恢复条款与块的对应。"""

    def span(value):
        start = text.find(value)
        if not value or start < 0 or start != text.rfind(value):
            raise Mismatch("旧版原文无法唯一定位")
        return start, start + len(value)

    parents = {}
    chunks = []
    ranges = []
    for block in blocks(text):
        if block.kind == "heading":
            parents = {n: t for n, t in parents.items() if n < block.level}
            parents[block.level] = heading(block)
        elif block.kind != "text":
            raise Mismatch("不支持回填含媒体的旧版切块")
        elif body := block.text.strip():
            titles = list(parents.values())
            for value in _legacy_segments(body):
                ranges.append(span(value))
                chunks.append(
                    dict(
                        chunk_index=len(chunks),
                        kind="text",
                        content=value,
                        title=titles[-1] if titles else file_title,
                        parent_title=titles[-2] if len(titles) >= 2 else "",
                    )
                )
    for link in links:
        start, end = span(link.text)
        link.chunks = [i for i, (a, b) in enumerate(ranges) if a < end and b > start]
        if not link.chunks:
            raise Mismatch("旧版正文缺少对应块")
    return chunks


def prepare(path: Path, rows: list[dict]):
    batch = path.parent.name
    first = rows[0]
    links = []
    text = path.read_text(encoding="utf-8")
    title = Path(first["file_name"]).stem
    chunks = chunk_markdown(text, title, links=links)
    if len(chunks) != len(rows):
        chunks = _legacy_chunks(text, title, links)
    if len(chunks) != len(rows):
        raise Mismatch("块数不同")
    for row, chunk in zip(rows, chunks, strict=True):
        if (
            row["import_id"] != batch
            or any(row[k] != first[k] for k in ("doc_id", "domain", "file_name"))
            or any(
                row[k] != chunk[k]
                for k in ("chunk_index", "title", "parent_title", "kind", "content")
            )
        ):
            raise Mismatch("批次、标题或原文不匹配")
    return build_structure(
        first["doc_id"], batch, first["file_name"], first["domain"], links, len(rows)
    )


def verify_active(client, doc):
    # 旧批次清理异常或并发重导时，不能随文件遍历顺序选择一个版本。
    rows = client.query(
        collection_name=settings.milvus.collection,
        filter=f"doc_id == {json.dumps(doc['doc_id'])}",
        output_fields=["import_id"],
        consistency_level="Strong",
        timeout=30,
        limit=1,
    )
    if (
        not rows
        or rows[0]["import_id"] != doc["import_id"]
        or client.query(
            collection_name=settings.milvus.collection,
            filter=(
                f"doc_id == {json.dumps(doc['doc_id'])} "
                f"and import_id != {json.dumps(doc['import_id'])}"
            ),
            output_fields=["import_id"],
            consistency_level="Strong",
            timeout=30,
            limit=1,
        )
    ):
        raise Mismatch("Milvus 中的有效批次已变化或存在多个版本")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="确认匹配后写入 Neo4j")
    parser.add_argument("--task", help="仅处理指定导入批次 t-...")
    args = parser.parse_args()
    cfg = settings.milvus
    if not cfg.uri or (args.apply and not settings.neo4j.enabled):
        parser.error("需要配置 Milvus，写入时还需启用 Neo4j")
    files = sorted((settings.storage.root / "md").glob("t-*/*.enriched.md"))
    if args.task:
        files = [p for p in files if p.parent.name == args.task]
    if not files:
        parser.error("未找到对应的 enriched.md")
    ok = skipped = failed = 0
    print("写入 Neo4j" if args.apply else "仅核对 Milvus 与 Markdown")
    try:
        with closing(
            MilvusClient(uri=cfg.uri, token=cfg.token, db_name=cfg.db_name, timeout=30)
        ) as client:
            for path in files:
                batch = path.parent.name
                try:
                    rows = snapshot(client, batch)
                    if not rows:
                        skipped += 1
                        print(batch, "跳过，Milvus 中没有该批次")
                        continue
                    data = prepare(path, rows)
                    verify_active(client, data.document)
                    if args.apply:
                        graph_store.replace(data)
                    ok += 1
                    print(batch, path.name, len(rows), "块", len(data.edges), "条关系")
                except Exception as exc:
                    failed += 1
                    print(
                        batch,
                        "未处理",
                        type(exc).__name__,
                        str(exc) if isinstance(exc, Mismatch) else "",
                    )
    except Exception as exc:
        print(f"无法读取 Milvus，请检查连接和集合配置（{type(exc).__name__}）")
        return 1
    finally:
        graph_store.close()
    print(f"成功 {ok}，跳过 {skipped}，失败 {failed}")
    return int(bool(failed or not ok))


if __name__ == "__main__":
    raise SystemExit(main())
