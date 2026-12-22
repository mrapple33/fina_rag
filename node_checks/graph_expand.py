"""只调用 graph_expand。预置上游 State，按批次读取 Milvus 真值核对扩展结果。"""

import json
import re
from contextlib import closing
from unittest.mock import patch

from pymilvus import MilvusClient

from api.graphs.retrieval import nodes
from api.services import graph_store, retrieval
from api.services.graph_structure import chunk_key

from .check import DATA, Skip, call, case, cfg, report

SAMPLES = json.loads((DATA / "graph_expand.json").read_text(encoding="utf-8"))
RANGES = json.loads((DATA / "graph_ranges.json").read_text(encoding="utf-8"))


def _seed(sample):
    """单独读出一份文档的原始块，与图谱节点回查的结果独立比对。"""
    milvus = cfg.milvus
    with closing(
        MilvusClient(uri=milvus.uri, token=milvus.token, db_name=milvus.db_name, timeout=12)
    ) as client:
        rows = client.query(
            collection_name=milvus.collection,
            filter=f'domain == "{sample["domain"]}" and file_name like "{sample["prefix"]}%"',
            output_fields=["chunk_id", *retrieval.CHUNK_FIELDS],
            consistency_level="Strong",
            limit=2048,
            timeout=15,
        )
    rows = [r for r in rows if r["file_name"].startswith(sample["prefix"])]
    if not rows:
        raise Skip(f"缺少样本文档 {sample['prefix']}")
    assert len({(r["doc_id"], r["import_id"]) for r in rows}) == 1, "样本文档批次不唯一"
    truth = {r["chunk_index"]: r for r in rows}
    assert len(truth) == len(rows)
    row = truth[sample["index"]]
    assert sample["from"] in row["content"]
    if "range" in sample:
        assert sample["range"] in row["content"] and sample["to"] not in row["content"]
        report["range_sample"] = sample
    else:
        assert sample["to"] in row["content"]
    doc = retrieval._local_doc(row, row["chunk_id"], 0.9)
    doc["rrf_score"] = 1 / (cfg.fusion.rrf_k + 1)
    return doc, truth


def _run(samples, *, live=True):
    if live and (not cfg.neo4j.enabled or not cfg.milvus.uri):
        raise Skip("未启用 Neo4j 或缺少 Milvus 配置")
    seeds = []
    truth = {}
    for sample in samples:
        doc, rows = _seed(sample)
        seeds.append(doc)
        truth[chunk_key(doc["doc_id"], doc["import_id"], doc["chunk_index"])] = (sample, rows)
    web = [{"chunk_id": None, "source": "web", "title": "模拟网页", "content": "仅检查候选顺序"}]
    state = {
        "rewritten_query": " ".join(s["query"] for s in samples),
        "domains": [s["domain"] for s in samples],
        "fused_docs": seeds,
        "web_docs": web,
        "candidates": seeds + web,
    }
    try:
        out = call(nodes.graph_expand, state)
    finally:
        graph_store.close()
    assert set(out) == {"graph_docs", "candidates"} and "mutated_inputs" not in report
    hits = out["graph_docs"]
    assert out["candidates"] == seeds + hits + web
    ids = [d["chunk_id"] for d in seeds + hits]
    assert len(ids) == len(set(ids)), "重复召回"
    assert 0 < len(hits) <= cfg.neo4j.expand_top_k
    confirmed = set()
    for hit in hits:
        path = hit["graph_path"]
        sample, rows = truth[path["seed"]]
        raw = rows[hit["chunk_index"]]
        assert hit["source"] == "local" and hit["chunk_id"] == str(raw["chunk_id"])
        assert all(
            hit[k] == raw[k] for k in ("doc_id", "import_id", "domain", "file_name", "content")
        )
        if (
            path["relation"] == "REFERENCES"
            and path["from_title"] == sample["from"]
            and path["to_title"] == sample["to"]
            and sample["to"] in raw["content"]
        ):
            confirmed.add(sample["domain"])
    report["confirmed_domains"] = sorted(confirmed)
    report["counts"] = {
        "before": len(state["candidates"]),
        "new": len(hits),
        "after": len(out["candidates"]),
    }
    required = min(cfg.neo4j.seed_top_k, cfg.neo4j.expand_top_k, len(samples))
    assert {s["domain"] for s in samples[:required]} <= confirmed, "缺少预期的引用路径"


@case("商业银行法第七十八条，召回区间内的第七十五条")
def graph_expand_range_bank():
    _run([RANGES["BANK-01"]])


@case("证券法第七十三条，召回区间内的第六十七条")
def graph_expand_range_sec():
    _run([RANGES["SEC-01"]])


@case("保险法第一百七十一条，召回区间内的第一百六十五条")
def graph_expand_range_ins():
    _run([RANGES["INS-01"]])


@case("适当性管理办法第四十一条，召回区间内的第二十三条")
def graph_expand_range_sec06():
    _run([RANGES["SEC-06"]])


@case("适当性管理办法第四十一条，仅本用例临时将扩展上限提高至 12，核对完整区间原文")
def graph_expand_range_sec06_full():
    sample = RANGES["SEC-06"]
    with patch.object(cfg.neo4j, "expand_top_k", 12):
        report["test_expand_top_k"] = cfg.neo4j.expand_top_k
        _run([sample])
    targets = [f"第{n}条" for n in "十八 十九 二十 二十一 二十二 二十三 二十四".split()]
    covered = report["covered_range"] = {}
    for doc in report["delta"]["graph_docs"]:
        path = doc["graph_path"]
        if (
            path["relation"] == "REFERENCES"
            and path["from_title"] == sample["from"]
            and path["to_title"] in targets
        ):
            for title in targets:
                if re.search(rf"(?m)^{title}\s", doc["content"]):
                    covered[title] = doc["chunk_index"]
    assert set(covered) == set(targets), "未召回区间内全部条款的正文"


@case("真实 Neo4j 与 Milvus，银行单一输入块")
def graph_expand_bank():
    _run(SAMPLES[:1])


@case("真实 Neo4j 与 Milvus，证券单一输入块")
def graph_expand_sec():
    _run(SAMPLES[1:2])


@case("真实 Neo4j 与 Milvus，保险单一输入块")
def graph_expand_ins():
    _run(SAMPLES[2:])


@case("真实 Neo4j 与 Milvus，三个领域同时作为输入")
def graph_expand():
    _run(SAMPLES)


@case("模拟两库输入与显式引用，检查 graph_expand 返回值和候选顺序")
def graph_expand_control():
    rows = []
    hits = []
    for sample in SAMPLES:
        domain = sample["domain"]
        index = sample["index"]
        base = dict(
            domain=domain, doc_id=domain, import_id="demo", file_name=sample["prefix"] + "示例.md"
        )
        seed = {
            **base,
            "chunk_id": domain + "-1",
            "chunk_index": index,
            "title": sample["from"],
            "content": f"{sample['from']} 适用本办法{sample['to']}。",
        }
        target = {
            **base,
            "chunk_id": domain + "-2",
            "chunk_index": index + 1,
            "title": sample["to"],
            "content": f"{sample['to']} 模拟关联条款。",
        }
        rows.append([seed, target])
        hits.append(
            dict(
                key=chunk_key(domain, "demo", index + 1),
                position=index + 1,
                path=dict(
                    seed=chunk_key(domain, "demo", index),
                    relation="REFERENCES",
                    from_title=sample["from"],
                    to_title=sample["to"],
                ),
            )
        )
    limit = min(cfg.neo4j.seed_top_k, cfg.neo4j.expand_top_k, len(hits))
    with (
        patch(__name__ + ".MilvusClient") as source,
        patch.object(graph_store, "related", return_value=hits[:limit]),
        patch.object(retrieval, "MilvusClient") as client,
    ):
        source.return_value.query.side_effect = rows
        client.return_value.query.return_value = [pair[1] for pair in rows[:limit]]
        _run(SAMPLES, live=False)
