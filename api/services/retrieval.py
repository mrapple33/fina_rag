"""本地召回、两路 RRF 融合、DashScope 重排与分数断崖过滤。"""

import json
import math
from contextlib import closing

from pymilvus import AnnSearchRequest, MilvusClient, WeightedRanker

from api.core.config import settings
from api.services import graph_store
from api.services.chat_models import DOMAINS
from api.services.graph_structure import chunk_key
from api.services.vector_store import encode


def search(text: str, domains: list[str], limit: int) -> list[dict]:
    cfg = settings.milvus
    if not cfg.uri:
        raise ValueError("请配置 MILVUS_URI")
    if not domains or not set(domains).issubset(DOMAINS):
        raise ValueError("无效的召回领域")
    expr = "domain in " + json.dumps(domains)
    dense, sparse = encode([text])[0]
    requests = [
        AnnSearchRequest(
            data=[vector],
            anns_field=field,
            expr=expr,
            limit=limit,
            param={"metric_type": metric, "params": {}},
        )
        for field, vector, metric in (
            ("dense_vector", dense, cfg.metric_type),
            ("sparse_vector", sparse, "IP"),
        )
    ]
    ranker = WeightedRanker(cfg.hybrid_dense_weight, cfg.hybrid_sparse_weight, norm_score=True)
    with closing(
        MilvusClient(uri=cfg.uri, token=cfg.token, db_name=cfg.db_name, timeout=30)
    ) as client:
        hits = client.hybrid_search(
            collection_name=cfg.collection,
            reqs=requests,
            ranker=ranker,
            limit=limit,
            output_fields=CHUNK_FIELDS,
            consistency_level="Strong",
            timeout=30,
        )
        docs = []
        for hit in hits[0] if hits else []:
            entity = hit["entity"]
            chunk_id = hit.get("chunk_id", hit.get("id"))
            if chunk_id is None:
                raise ValueError("Milvus 返回结果缺少 chunk_id")
            docs.append(_local_doc(entity, chunk_id, float(hit["distance"])))
        return docs


CHUNK_FIELDS = [
    "content",
    "title",
    "file_name",
    "parent_title",
    "domain",
    "doc_id",
    "import_id",
    "chunk_index",
    "source_url",
    "kind",
]


def _local_doc(entity, chunk_id, score):
    parts = (entity.get("file_name"), entity.get("parent_title"), entity.get("title"))
    title = " · ".join(dict.fromkeys(part for part in parts if part))
    return {
        **entity,
        "chunk_id": str(chunk_id),
        "source": "local",
        "title": title,
        "url": entity.get("source_url") or None,
        "score": score,
    }


def fetch_chunks(keys: list[tuple[str, str, int, str]]) -> dict[str, dict]:
    if not keys:
        return {}
    cfg = settings.milvus
    timeout = settings.neo4j.timeout_seconds
    expr = " or ".join(
        f"(doc_id == {json.dumps(doc)} and import_id == {json.dumps(batch)} "
        f"and chunk_index == {int(index)} and domain == {json.dumps(domain)})"
        for doc, batch, index, domain in keys
    )
    with closing(
        MilvusClient(uri=cfg.uri, token=cfg.token, db_name=cfg.db_name, timeout=timeout)
    ) as client:
        rows = client.query(
            collection_name=cfg.collection,
            filter=expr,
            output_fields=["chunk_id", *CHUNK_FIELDS],
            consistency_level="Strong",
            limit=len(keys),
            timeout=timeout,
        )
    return {
        chunk_key(row["doc_id"], row["import_id"], row["chunk_index"]): _local_doc(
            row, row["chunk_id"], 0.0
        )
        for row in rows
    }


def expand(fused: list[dict]) -> list[dict]:
    cfg = settings.neo4j
    sources = {chunk_key(d["doc_id"], d["import_id"], d["chunk_index"]): d for d in fused}
    seeds = [
        {"key": key, "position": d["chunk_index"], "rank": i}
        for i, (key, d) in enumerate(sources.items())
        if i < cfg.seed_top_k
    ]
    hits = graph_store.related(seeds, cfg.expand_top_k, list(sources))
    targets = {}
    paths = {}
    for hit in hits:
        seed = sources[hit["path"]["seed"]]
        key = chunk_key(seed["doc_id"], seed["import_id"], hit["position"])
        if key == hit["key"] and key not in sources:
            targets[key] = (seed["doc_id"], seed["import_id"], hit["position"], seed["domain"])
            paths.setdefault(key, hit["path"])
    docs = fetch_chunks(list(targets.values()))
    return [{**docs[key], "graph_path": path} for key, path in paths.items() if key in docs]


def fuse(hybrid: list[dict], hyde: list[dict]) -> list[dict]:
    cfg = settings.fusion
    merged = {}
    for docs, weight in ((hybrid, cfg.weight_hybrid), (hyde, cfg.weight_hyde)):
        seen = set()
        for rank, doc in enumerate(docs, 1):
            key = doc["chunk_id"]
            if key in seen:
                continue
            seen.add(key)
            candidate = merged.setdefault(key, {**doc, "rrf_score": 0.0})
            candidate["rrf_score"] += weight / (cfg.rrf_k + rank)
    return sorted(merged.values(), key=lambda d: d["rrf_score"], reverse=True)[: cfg.top_k]


def rerank(query: str, docs: list[dict]) -> list[dict]:
    if not docs:
        return []
    cfg = settings.rerank
    if not cfg.api_key or not cfg.model:
        raise ValueError("请配置 RERANK_API_KEY 和 RERANK_MODEL")

    from dashscope import TextReRank

    try:
        response = TextReRank.call(
            model=cfg.model,
            api_key=cfg.api_key,
            query=query,
            documents=[d["content"] for d in docs],
            top_n=len(docs),
            instruct=cfg.instruct or None,
            request_timeout=cfg.timeout_seconds,
        )
    except Exception as exc:
        raise ValueError("DashScope 重排请求失败，请检查连接和模型配置") from exc
    if response.get("status_code") != 200:
        raise ValueError(f"DashScope 重排失败，HTTP {response.get('status_code')}")
    ranked = {}
    try:
        for item in response["output"]["results"]:
            index = item["index"]
            score = float(item["relevance_score"])
            if not 0 <= index < len(docs) or not math.isfinite(score):
                raise ValueError
            ranked[index] = {**docs[index], "score": score}
        if len(ranked) != len(docs):
            raise ValueError
    except ValueError, KeyError, TypeError, IndexError:
        raise ValueError("重排结果不完整或文档索引无效") from None
    return sorted(ranked.values(), key=lambda d: d["score"], reverse=True)


def is_primary(doc: dict) -> bool:
    cfg = settings.rerank
    return (
        doc["source"] == "local"
        and cfg.local_bonus > 0
        and doc["score"] >= max(cfg.local_min_score, cfg.min_score)
    )


def ranking_score(doc: dict) -> float:
    """只用于挑选上下文，保留模型给出的原始相关度。"""
    return doc["score"] + (settings.rerank.local_bonus if is_primary(doc) else 0)


def filter_docs(ranked: list[dict]) -> list[dict]:
    cfg = settings.rerank
    keep = 0
    # 先按原始分判定断崖。此处提前取 Top N 会漏掉分差很小的本地候选。
    for i, doc in enumerate(ranked):
        score = doc["score"]
        if score < cfg.min_score:
            break
        if i:
            prev = ranked[i - 1]["score"]
            gap = abs(prev - score)
            if gap >= cfg.abs_gap or gap / (abs(prev) + 1e-6) >= cfg.rel_gap:
                break
        keep += 1
    eligible = ranked[: max(cfg.min_docs, keep)]
    return sorted(eligible, key=ranking_score, reverse=True)[: cfg.top_n]
