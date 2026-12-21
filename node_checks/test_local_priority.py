"""独立检查重排后的选材、上下文和生成约束，不连接数据库和模型。"""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest

from api.core.config import settings
from api.graphs.retrieval import nodes
from api.services import retrieval

sample = json.loads((Path(__file__).parent / "data/search.json").read_text(encoding="utf-8"))
A, B, _, WEB = sample["docs"]
Q = sample["query"]
SEARCH = {"rewritten_query": Q, "domains": ["banking"]}


@pytest.fixture(autouse=True)
def config(monkeypatch):
    cfg = settings.rerank
    for name, value in {
        "top_n": 2,
        "min_docs": 1,
        "min_score": 0.3,
        "abs_gap": 0.5,
        "rel_gap": 0.25,
        "local_min_score": 0.8,
        "local_bonus": 0.08,
        "local_context_weight": 2,
    }.items():
        monkeypatch.setattr(cfg, name, value)
    monkeypatch.setattr(settings.retrieve, "context_max_chars", 24000)


def test_close_local_can_enter_top_n_without_changing_model_score():
    local = dict(A, score=0.92)
    web = dict(WEB, score=0.97)
    docs = [web, dict(WEB, score=0.95), local, dict(B, score=0.4)]
    before = deepcopy(docs)
    out = nodes.cliff_filter({"reranked_docs": docs})
    assert out["filtered_docs"] == [local, web]
    assert docs == before
    assert retrieval.ranking_score(local) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("local_score", "web_score", "preferred"),
    [(0.8, 0.85, True), (0.7999, 0.8, False), (0.81, 0.99, False)],
)
def test_threshold_and_limited_bonus(local_score, web_score, preferred):
    local = dict(A, score=local_score)
    web = dict(WEB, score=web_score)
    result = retrieval.filter_docs([web, local])
    assert result == ([local, web] if preferred else [web, local])


def test_raw_cliff_cannot_be_bridged_by_bonus(monkeypatch):
    monkeypatch.setattr(settings.rerank, "abs_gap", 0.06)
    web = dict(WEB, score=0.95)
    assert retrieval.filter_docs([web, dict(A, score=0.88)]) == [web]


def test_bonus_does_not_create_artificial_cliff(monkeypatch):
    monkeypatch.setattr(settings.rerank, "abs_gap", 0.05)
    web = dict(WEB, score=0.96)
    assert retrieval.filter_docs([A, web]) == [A, web]


def test_floor_and_fallback_cannot_promote_rejected_docs(monkeypatch):
    monkeypatch.setattr(settings.rerank, "min_score", 0.95)
    assert retrieval.filter_docs([B]) == [B]
    assert not retrieval.is_primary(B)
    monkeypatch.setattr(settings.rerank, "min_docs", 0)
    assert retrieval.filter_docs([B]) == []
    assert retrieval.filter_docs([]) == []


def test_disable_preference_and_web_only(monkeypatch):
    monkeypatch.setattr(settings.rerank, "local_bonus", 0.0)
    web = dict(WEB, score=0.98, content="网" * 8000)
    assert retrieval.filter_docs([web, A]) == [web, A]
    out = nodes.build_prompt({"filtered_docs": [A, web]})
    assert not any(d["primary"] for d in out["citations"])
    assert web["content"] in out["context"]
    assert retrieval.filter_docs([web]) == [web]


def test_weighted_budget_and_citations(monkeypatch):
    monkeypatch.setattr(settings.retrieve, "context_max_chars", 1500)
    local = dict(A, content="甲" * 8000)
    web = dict(WEB, score=0.95, content="乙" * 8000)
    out = nodes.build_prompt({"filtered_docs": [local, web]})
    context = out["context"]
    assert len(context) <= 1500
    assert 950 <= context.count("甲") <= 1000
    assert 400 <= context.count("乙") <= 500
    assert "[1] 云帆定存" in context and "[2] 示例天气" in context
    assert [(c["primary"], c["score"]) for c in out["citations"]] == [(True, 0.97), (False, 0.95)]


def test_web_cannot_consume_unused_budget_of_short_primary():
    web = dict(WEB, score=0.98, content="乙" * 8000)
    out = nodes.build_prompt({"filtered_docs": [dict(A, content="甲" * 600), web]})
    assert out["context"].count("甲") == 600
    assert out["context"].count("乙") == 299


@pytest.mark.parametrize("primary", [True, False])
def test_generate_marks_only_selected_citations(primary):
    state = {
        **SEARCH,
        "history": [],
        "query": Q,
        "context": "[1] 网络\n[2] 云帆定存",
        "citations": [{"source": "web"}, {"source": "local", "primary": primary}],
    }
    with patch.object(nodes.chat_models, "stream", return_value=iter(["模拟回答"])) as stream:
        nodes.generate(state)
    system = stream.call_args.args[1]
    assert ("知识库资料 [2] 是主要依据" in system) == primary
    assert ("如有冲突" in system) == primary


def test_trace_keeps_citation_order_and_duplicate_web_results():
    web = dict(WEB, score=0.98)
    state = {
        **SEARCH,
        "hybrid_docs": [A],
        "hyde_docs": [],
        "web_docs": [web, web.copy()],
        "relevant": True,
        "fused_docs": [],
        "reranked_docs": [web, web.copy(), A],
        "filtered_docs": [A, web],
    }
    trace = nodes._trace(state)
    assert trace["kept"] == 2
    assert [row["source"] for row in trace["reranked"]] == ["local", "web", "web"]
    assert trace["reranked"][0]["score"] == 0.97
    assert trace["reranked"][0]["ranking_score"] == pytest.approx(1.05)
    assert trace["reranked"][2]["ranking_score"] is None
    assert len(state["reranked_docs"]) == 3
