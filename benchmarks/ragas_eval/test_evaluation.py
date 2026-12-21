"""离线回归测试。用合成数据检查实际上下文、会话隔离和评分绑定。"""

import json

import pytest

from api.core.config import settings
from api.graphs.retrieval import nodes
from api.graphs.retrieval.graph import build_retrieval_graph, retrieval_graph
from benchmarks.ragas_eval.prepare import pairs, template


def test_generation_input_and_history_isolation(monkeypatch):
    assert {"load_session", "save_session"} <= set(retrieval_graph.nodes)
    graph = build_retrieval_graph(persist_session=False)
    assert not {"load_session", "save_session"}.intersection(graph.nodes)
    assert set(graph.nodes) == set(retrieval_graph.nodes) - {"load_session", "save_session"}
    monkeypatch.setattr(settings.retrieve, "context_max_chars", 1000)
    doc = {"title": "模拟", "source": "local", "score": 0.9, "chunk_id": "1"}
    docs = [
        dict(doc, content="段一\n\n段二"),
        dict(doc, chunk_id="2", content="长" * 1500),
    ]
    state = nodes.build_prompt({"filtered_docs": docs})
    assert len(state["context_sections"]) == len(state["citations"]) == 2
    assert "\n\n".join(state["context_sections"]) == state["context"]
    assert state["context_sections"][0].endswith("段一\n\n段二")
    assert state["context_sections"][1].endswith("…")
    assert len(state["context"]) <= 1000


def test_modified_samples_and_incomplete_verdicts_are_rejected(tmp_path):
    data = [
        dict(id=f"{d}{n:02}", question="问题", answer="回答", context=["依据"], ground_truth="参考")
        for d in "BSI"
        for n in range(1, 11)
    ]

    def save(name, rows):
        (tmp_path / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    save("samples.jsonl", data)
    judges = [template(r) for r in data]
    save("judgments.jsonl", judges)
    with pytest.raises(ValueError, match="逐项判定"):
        list(pairs(tmp_path))
    for j in judges:
        j.update(
            context_useful=[1],
            reference=[{"claim": "参考", "matched": True, "support": [1]}],
            note="测试",
            reverse_questions=["甲", "乙", "丙"],
            noncommittal=False,
        )
    save("judgments.jsonl", judges)
    assert len(list(pairs(tmp_path))) == 30
    data[0]["context"] = ["变更"]
    save("samples.jsonl", data)
    with pytest.raises(ValueError, match="不对应"):
        list(pairs(tmp_path))
