"""生成待裁判模板，或用应用原有的 BGE-M3 客户端预计算评分向量。"""

import argparse
import hashlib
import json
from pathlib import Path


def key(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(row):
    fields = [row[k] for k in ("question", "answer", "context", "ground_truth")]
    return key(json.dumps(fields, ensure_ascii=False))


def read(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def samples_for_run(run):
    samples = read(run / "samples.jsonl")
    expected = {f"{p}{i:02}" for p in "BSI" for i in range(1, 11)}
    if len(samples) != len(expected) or {s["id"] for s in samples} != expected:
        raise ValueError("样本缺失或重复，请先完成本版 30 题采集")
    return samples


def template(row):
    return {
        "id": row["id"],
        "sample_sha256": fingerprint(row),
        "context_useful": [None] * len(row["context"]),
        "reference": [{"claim": "", "support": [], "matched": None}],
        "additional": [],
        "reverse_questions": ["", "", ""],
        "noncommittal": None,
        "note": "",
    }


def pairs(run):
    samples = samples_for_run(run)
    judges = read(run / "judgments.jsonl")
    for s, j in zip(samples, judges, strict=True):
        if s["id"] != j["id"] or fingerprint(s) != j["sample_sha256"]:
            raise ValueError(f"{s['id']} 采样与裁判记录不对应，禁止沿用其他轮次的判定")
        count = len(s["context"])
        flags = j["context_useful"]
        questions = j["reverse_questions"]
        valid = (
            len(flags) == count
            and all(type(v) is int and v in (0, 1) for v in flags)
            and j["reference"]
            and j["note"].strip()
            and type(j["noncommittal"]) is bool
            and len(questions) == len(set(questions)) == 3
            and all(q.strip() for q in questions)
            and all(type(r["matched"]) is bool for r in j["reference"])
            and all(
                c["claim"].strip()
                and isinstance(c["support"], list)
                and all(type(i) is int and 1 <= i <= count for i in c["support"])
                for c in j["reference"] + j["additional"]
            )
        )
        if not valid:
            raise ValueError(f"{s['id']} 请完成逐项判定，核对支持片段的编号")
        yield s, j


def prepare(run):
    path = run / "judgments.jsonl"
    samples = samples_for_run(run)
    if not path.exists():
        with path.open("x", encoding="utf-8") as file:
            for s in samples:
                print(json.dumps(template(s), ensure_ascii=False), file=file)
        print(f"待裁判模板已生成，请填写 {path} 后再次执行本命令")
        return

    from itertools import batched

    from api.core.config import settings
    from api.services.vector_store import encode

    texts = {}
    for s, j in pairs(run):
        for t in (s["question"], s["answer"], s["ground_truth"], *j["reverse_questions"]):
            texts[key(t)] = t
    vectors = {}
    for batch in batched(texts, settings.bge_m3.batch_size, strict=False):
        response = encode([texts[k] for k in batch])
        for name, (dense, _) in zip(batch, response, strict=True):
            vectors[name] = dense
    # 中间产物不进 Git，也不存入 Milvus。
    (run / "vectors.json").write_text(json.dumps(vectors, allow_nan=False), encoding="utf-8")
    print(f"完成 {len(samples)} 题，共 {len(vectors)} 条 BGE-M3 稠密向量")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    prepare(parser.parse_args().run)
