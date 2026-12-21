"""回放外部裁判逐条作出的语义判定，调用 RAGAS 的五个指标。"""

import argparse
import asyncio
import json
import os
from collections import deque
from pathlib import Path

os.environ["RAGAS_DO_NOT_TRACK"] = "true"
os.environ["HF_HUB_OFFLINE"] = "1"

import ragas
from ragas.embeddings.base import BaseRagasEmbedding
from ragas.llms.base import InstructorBaseRagasLLM
from ragas.metrics.collections import (
    AnswerCorrectness,
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
    Faithfulness,
)

from .prepare import key, pairs


class Vectors(BaseRagasEmbedding):
    def __init__(self, path):
        super().__init__()
        self.data = json.loads(path.read_text(encoding="utf-8"))

    def embed_text(self, text, **kwargs):
        return self.data[key(text)]

    async def aembed_text(self, text, **kwargs):
        return self.embed_text(text)


def verdict(item, field):
    support = item["support"]
    return {
        "statement": item["claim"],
        field: int(bool(support)),
        "reason": f"支持片段 {support}" if support else "上下文依据不足",
    }


class ReplayJudge(InstructorBaseRagasLLM):
    """逐题回放 RAGAS 0.4.4 所需的结构化判断，禁止自动改用被测模型。"""

    def __init__(self, judge):
        self.judge = judge
        self.questions = iter(judge["reverse_questions"])
        self.useful = iter(judge["context_useful"])
        ref = judge["reference"]
        matched = [x for x in ref if x["matched"]]
        self.claims = matched + judge["additional"]
        self.reference = ref
        # Faithfulness 拆回答一次，AnswerCorrectness 按回答、参考答案各拆一次。
        self.statements = deque([self.claims, self.claims, ref])

    def generate(self, prompt, response_model):
        match response_model.__name__:
            case "StatementGeneratorOutput":
                return response_model(statements=[x["claim"] for x in self.statements.popleft()])
            case "NLIStatementOutput":
                return response_model(statements=[verdict(x, "verdict") for x in self.claims])
            case "ContextPrecisionOutput":
                return response_model(verdict=next(self.useful), reason=self.judge["note"])
            case "ContextRecallOutput":
                return response_model(
                    classifications=[verdict(x, "attributed") for x in self.reference]
                )
            case "AnswerRelevanceOutput":
                return response_model(
                    question=next(self.questions), noncommittal=int(self.judge["noncommittal"])
                )
            case "ClassificationWithReason":
                groups = {
                    "TP": [x for x in self.reference if x["matched"]],
                    "FN": [x for x in self.reference if not x["matched"]],
                    "FP": self.judge["additional"],
                }
                return response_model(
                    **{
                        name: [
                            {"statement": x["claim"], "reason": self.judge["note"]} for x in items
                        ]
                        for name, items in groups.items()
                    }
                )
            case _:
                raise ValueError(f"未知的 RAGAS 裁判类型 {response_model}")

    async def agenerate(self, prompt, response_model):
        return self.generate(prompt, response_model)


async def evaluate(sample, judge, embeddings):
    llm = ReplayJudge(judge)
    q, a, docs, ref = (sample[k] for k in ("question", "answer", "context", "ground_truth"))
    if not docs or not llm.claims:
        raise ValueError(f"{sample['id']} 无上下文或无可判定主张，需单独报告拒答")
    metrics = {
        "faithfulness": (Faithfulness(llm=llm), {"response": a, "retrieved_contexts": docs}),
        "answer_relevancy": (
            AnswerRelevancy(llm=llm, embeddings=embeddings, strictness=3),
            {"response": a},
        ),
        "context_precision": (
            ContextPrecision(llm=llm),
            {"reference": ref, "retrieved_contexts": docs},
        ),
        "context_recall": (ContextRecall(llm=llm), {"reference": ref, "retrieved_contexts": docs}),
        "answer_correctness": (
            AnswerCorrectness(llm=llm, embeddings=embeddings, weights=[0.75, 0.25]),
            {"response": a, "reference": ref},
        ),
    }
    scores = {}
    for name, (metric, fields) in metrics.items():
        scores[name] = float((await metric.ascore(user_input=q, **fields)).value)
    if llm.statements or list(llm.questions) or list(llm.useful):
        raise ValueError("RAGAS 调用次序发生变化")
    return scores


async def main(run):
    if ragas.__version__ != "0.4.4":
        raise RuntimeError("请使用配套的 ragas==0.4.4 环境")
    vectors = Vectors(run / "vectors.json")
    results = []
    for sample, judge in pairs(run):
        scores = await evaluate(sample, judge, vectors)
        results.append(
            {
                "id": sample["id"],
                "sample_sha256": judge["sample_sha256"],
                "judge_sha256": key(json.dumps(judge, sort_keys=True)),
                **scores,
            }
        )
        print(sample["id"], *[round(v, 4) for v in scores.values()], flush=True)
    (run / "scores.jsonl").write_text(
        "".join(json.dumps(row, allow_nan=False) + "\n" for row in results), encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    asyncio.run(main(parser.parse_args().run))
