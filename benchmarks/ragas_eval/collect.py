"""从项目根运行 python -m benchmarks.ragas_eval.collect 采集实际生成输入和输出。"""

import argparse
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

from api.core.config import settings
from api.graphs.retrieval.graph import build_retrieval_graph

from .verify_golden import DOMAINS, read_rows


def configuration():
    cfg = settings
    health = httpx.get(f"{cfg.bge_m3.base_url}/health", trust_env=False, timeout=8)
    health.raise_for_status()
    runtime = health.json()
    if runtime.get("status") != "ready":
        raise RuntimeError("本机向量服务尚未就绪")
    if "{context}" not in cfg.prompt.answer:
        raise ValueError("回答模板未传入 context")
    return {
        "llm": cfg.llm.model,
        "temperature": cfg.llm.temperature,
        "embedding": "BGE-M3",
        "device": runtime["device"],
        "gpu": runtime.get("gpu"),
        "web": cfg.mcp_web.enabled,
        "collection": cfg.milvus.collection,
        **(
            {"graph": {"seeds": cfg.neo4j.seed_top_k, "limit": cfg.neo4j.expand_top_k}}
            if cfg.neo4j.enabled and cfg.neo4j.expand_enabled
            else {}
        ),
        "retrieve": cfg.retrieve.model_dump(),
        "fusion": cfg.fusion.model_dump(),
        "rerank": cfg.rerank.model_dump(exclude={"api_key", "instruct"}),
        "prompt_hash": hashlib.sha256(cfg.prompt.model_dump_json().encode()).hexdigest(),
    }


def collect(graph, question):
    start = time.perf_counter()
    state = graph.invoke({"query": question, "history": []})
    contexts = state.get("context_sections", [])
    if "\n\n".join(contexts) != state.get("context", "") or len(contexts) != len(
        state["citations"]
    ):
        raise ValueError("引用和生成上下文不一致")
    return {
        "question": question,
        "answer": state["answer"],
        "context": contexts,
        "rewritten_query": state.get("rewritten_query"),
        "domains": state.get("domains", []),
        "citations": state["citations"],
        **(
            {"graph_paths": [d["graph_path"] for d in state["graph_docs"]]}
            if "graph_docs" in state
            else {}
        ),
        "branch": "generate" if contexts else "not_found" if state["relevant"] else "chitchat",
        "errors": {k: v for k, v in state.items() if k.endswith("_error")},
        "elapsed_s": round(time.perf_counter() - start, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="结果目录，重用同一目录会续跑")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    args.run.mkdir(parents=True, exist_ok=True)
    config = configuration()
    meta = args.run / "run.json"
    if meta.exists():
        if json.loads(meta.read_text(encoding="utf-8"))["config"] != config:
            raise ValueError("配置发生变化，请创建新的结果目录")
    else:
        info = {"started": datetime.now().astimezone().isoformat(), "config": config}
        meta.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    graph = build_retrieval_graph(persist_session=False)
    output = args.run / "samples.jsonl"
    samples = {}
    if output.exists():
        with output.open(encoding="utf-8") as existing:
            for line in existing:
                row = json.loads(line)
                samples[row["id"]] = row
    pending = []
    for row, source in zip(read_rows("golden.jsonl"), read_rows("sources.jsonl"), strict=True):
        code = source["id"]
        if row["question"] != source["question"]:
            raise ValueError(f"{code} 索引不匹配")
        if code in samples:
            if any(samples[code][k] != v for k, v in row.items()):
                raise ValueError(f"{code} 问答已变动，请新建目录")
            continue
        pending.append((code, source["type"], row))

    def one(item):
        code, kind, row = item
        try:
            result = collect(graph, row["question"])
        except Exception as exc:
            print(code, type(exc).__name__, "采集失败，请续跑", flush=True)
            return None
        return {
            "id": code,
            "domain": DOMAINS[code[0]],
            "type": kind,
            **result,
            "ground_truth": row["ground_truth"],
        }

    failures = 0
    with (
        output.open("a", encoding="utf-8", newline="\n") as file,
        ThreadPoolExecutor(max_workers=args.workers) as pool,
    ):
        for record in pool.map(one, pending):
            if record is None:
                failures += 1
                continue
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
            print(
                record["id"],
                record["branch"],
                len(record["context"]),
                record["elapsed_s"],
                list(record["errors"]),
                flush=True,
            )
    if failures:
        raise SystemExit(f"{failures} 题失败，请用同一目录续跑")


if __name__ == "__main__":
    logging.disable(logging.INFO)
    main()
