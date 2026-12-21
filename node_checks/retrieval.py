"""检索各节点独立构造 State，不沿用上一个节点的输出。"""

import json
from unittest.mock import patch

from api.graphs.retrieval import nodes
from api.services import chat_store, retrieval

from .check import DATA, call, case, cfg, report, watch_encoder

sample = json.loads((DATA / "search.json").read_text(encoding="utf-8"))
Q = sample["query"]
HISTORY = sample["history"]
A, B, C, WEB = sample["docs"]
SESSION = {"user_id": "demo", "session_id": "sample-session"}
SEARCH = {"rewritten_query": Q, "domains": ["banking"]}
RECALL = {"hybrid_docs": [B, A, A], "hyde_docs": [A, C], "web_docs": [WEB]}
CITE = {"source": "local", "title": A["title"], "chunk_id": "101", "score": 0.97}


def fake_db(client):
    m = cfg.mongo
    db = client.return_value[m.db]
    db[m.session_collection].find_one.return_value = {
        "_id": SESSION["session_id"],
        "user_id": "demo",
        "title": "新会话",
        "created_at": "2026-01-01",
        "updated_at": "2026-01-01",
    }
    return db[m.message_collection]


@case("真实 MongoStore，模拟 MongoClient")
def load_session():
    with patch.object(chat_store, "MongoClient") as client:
        messages = fake_db(client)
        rows = [dict(**msg, _id=str(i), created_at="2026-01-01") for i, msg in enumerate(HISTORY)]
        cursor = messages.find.return_value.sort.return_value
        cursor.limit.return_value = rows[::-1]
        out = call(nodes.load_session, {**SESSION, "query": "那它多少钱起存？"})
        cursor.limit.assert_called_once_with(cfg.retrieve.history_limit)
        assert out["history"] == HISTORY


@case("真实 LLM，多轮指代")
def classify_intent():
    out = call(nodes.classify_intent, {"history": HISTORY, "query": "那它多少钱起存？"})
    assert out["relevant"] and out["domains"] == ["banking"]
    assert "云帆" in out["rewritten_query"] and "起存" in out["rewritten_query"]


@case("真实 LLM，闲聊分支")
def intent_chat():
    out = call(nodes.classify_intent, {"history": [], "query": "你好，讲个笑话吧。"})
    assert not out["relevant"] and not out["domains"]


def local_search(node, channel):
    hit = {
        "id": 101,
        "distance": 0.86,
        "entity": {k: v for k, v in A.items() if k not in ("chunk_id", "source", "score")},
    }

    def capture(texts):
        report["encoded_text"] = texts[0]
        if channel == "hyde":
            assert texts[0] != Q and "云帆" in texts[0]
        else:
            assert texts == [Q]
        return original(texts)

    original = retrieval.encode
    with (
        watch_encoder(),
        patch.object(retrieval, "encode", side_effect=capture),
        patch.object(retrieval, "MilvusClient") as factory,
    ):
        search = factory.return_value.hybrid_search
        search.return_value = [[hit]]
        out = call(node, SEARCH.copy())
        assert set(out) == {channel + "_docs"}
        assert out[channel + "_docs"][0]["chunk_id"] == "101"
        assert [c["batch"] for c in report["embedding_calls"]] == [1]
        reqs = search.call_args.kwargs["reqs"]
        assert [r.anns_field for r in reqs] == ["dense_vector", "sparse_vector"]
        assert all(r.expr == 'domain in ["banking"]' for r in reqs)
        assert len(reqs[0].data[0]) == cfg.milvus.dense_dim and reqs[1].data[0]
        assert all(isinstance(k, int) for k in reqs[1].data[0])
        report["dense_dim"] = len(reqs[0].data[0])
        report["sparse_nnz"] = len(reqs[1].data[0])
        report["requests"] = [
            {
                "field": r.anns_field,
                "metric": r.param["metric_type"],
                "limit": r.limit,
                "filter": r.expr,
            }
            for r in reqs
        ]


@case("常驻 BGE-M3，模拟 Milvus 返回")
def hybrid_search():
    local_search(nodes.hybrid_search, "hybrid")


@case("真实 HyDE 和常驻 BGE-M3，模拟 Milvus 返回")
def hyde_search():
    local_search(nodes.hyde_search, "hyde")


@case("真实 MCP，使用公开主题作为模拟问题")
def mcp_web_search():
    from api.services import web_search

    if not cfg.mcp_web.enabled:
        from .check import Skip

        raise Skip("未启用 MCP")
    original = web_search._call

    async def observe(*args):
        try:
            result = await original(*args)
        except Exception as exc:
            while isinstance(exc, BaseExceptionGroup):
                exc = exc.exceptions[0]
            report["tool_error_type"] = type(exc).__name__
            if hasattr(exc, "response"):
                report["http_status"] = exc.response.status_code
            raise
        report["parts"] = [p.type for p in result.content]
        for part in result.content:
            if part.type == "text":
                try:
                    raw = json.loads(part.text)
                except ValueError:
                    report["format"] = "text"
                    continue
                report["format"] = type(raw).__name__
                if isinstance(raw, dict):
                    report["fields"] = list(raw)[:15]
                    pages = raw.get("pages")
                    if isinstance(pages, list) and pages:
                        report["pages"] = len(pages)
                        report["page_fields"] = list(pages[0])
                        # 对照现有解析器，独立检查 pages 是否包含可用的条目。
                        report["parseable_pages"] = sum(
                            bool(p.get("url") and (p.get("snippet") or p.get("content")))
                            for p in pages
                            if isinstance(p, dict)
                        )
                break
        return result

    with patch.object(web_search, "_call", observe):
        out = call(nodes.mcp_web_search, {"rewritten_query": "中国人民银行 存款保险 标识"})
    docs = out["web_docs"]
    report["count"] = len(docs)
    if report.get("parseable_pages"):
        assert len(docs) == min(report["parseable_pages"], cfg.retrieve.mcp_web_top_k)
    assert 0 < len(docs) <= cfg.retrieve.mcp_web_top_k, "未提取有效条目或超出上限"
    assert all(d["url"] and d["content"] and d["source"] == "web" for d in docs)


@case("模拟重复命中与网络结果")
def fusion():
    out = call(nodes.fusion, RECALL.copy())
    fused = out["fused_docs"]
    assert [d["chunk_id"] for d in fused] == ["101", "102", "103"]
    assert out["candidates"] == fused + [WEB]
    expected = cfg.fusion.weight_hybrid / (cfg.fusion.rrf_k + 2)
    expected += cfg.fusion.weight_hyde / (cfg.fusion.rrf_k + 1)
    assert abs(fused[0]["rrf_score"] - expected) < 1e-10


@case("真实 DashScope，输入四条模拟候选")
def rerank():
    from dashscope import TextReRank

    original = TextReRank.call

    def observe(**kwargs):
        response = original(**kwargs)
        report["http_status"] = response.get("status_code")
        report["service_code"] = response.get("code")
        return response

    with patch.object(TextReRank, "call", side_effect=observe):
        out = call(nodes.rerank, {**SEARCH, "candidates": [C, WEB, B, A]})
    ranked = out["reranked_docs"]
    assert len(ranked) == 4 and ranked[0]["chunk_id"] == "101"
    scores = [item["score"] for item in ranked]
    assert scores == sorted(scores, reverse=True)


@case("模拟重排分数")
def cliff_filter():
    out = call(nodes.cliff_filter, {"reranked_docs": [A, B, C, WEB]})
    assert out["filtered_docs"] == [A, B] and nodes.route_after_filter(out) == "build_prompt"


@case("模拟全低分候选，检查保底")
def cliff_low():
    out = call(nodes.cliff_filter, {"reranked_docs": [WEB]})
    assert out["filtered_docs"] == [WEB][: cfg.rerank.min_docs]


@case("离线模拟原分接近的网页与知识库，检查加权后的名额与顺序")
def local_priority():
    docs = [
        dict(WEB, title="云帆定存介绍", content="存期以合同为准。", score=0.97),
        dict(WEB, title="云帆定存问答", content="请查看产品说明。", score=0.95),
        dict(A, score=0.92),
    ]
    with patch.object(cfg.rerank, "top_n", 2):
        out = call(nodes.cliff_filter, {"reranked_docs": docs})
    assert out["filtered_docs"] == [docs[2], docs[0]]


@case("模拟本地与网络引用")
def build_prompt():
    out = call(nodes.build_prompt, {"filtered_docs": [A, WEB]})
    assert "[1] 云帆定存" in out["context"] and "[2] 示例天气" in out["context"]
    assert len(out["context"]) <= cfg.retrieve.context_max_chars
    assert out["citations"][0]["chunk_id"] == "101"
    assert out["citations"][1]["url"] == WEB["url"]


@case("离线模拟生成，记录主要依据的引用编号")
def generate_priority():
    state = {
        **SEARCH,
        "history": [],
        "query": Q,
        "context": "[1] 云帆定存\n" + A["content"] + "\n\n[2] 示例天气\n" + WEB["content"],
        "citations": [dict(CITE, primary=True), {"source": "web", "primary": False}],
    }
    with patch.object(nodes.chat_models, "stream", return_value=iter(["模拟回答", " [1]"])) as stub:
        call(nodes.generate, state)
    report["system"] = stub.call_args.args[1]
    assert "知识库资料 [1] 是主要依据" in report["system"]


@case("真实流式 LLM，模拟资料")
def generate():
    data = {
        **SEARCH,
        "history": HISTORY,
        "query": "那它多少钱起存？",
        "context": "[1] 云帆定存\n" + A["content"],
        "citations": [CITE],
    }
    out = call(nodes.generate, data)
    assert "3700" in out["answer"].replace(",", "") and "[1]" in out["answer"]
    assert report["events"][1]["data"]["citations"] == [CITE]


@case("真实流式 LLM，模拟闲聊")
def chitchat():
    out = call(nodes.chitchat, {"history": [], "query": "早上好！"})
    assert out["answer"].startswith("我只是一个金融检索助手") and not out["citations"]


@case("模拟空召回")
def not_found():
    state = {"filtered_docs": []}
    assert nodes.route_after_filter(state) == "not_found"
    out = call(nodes.not_found, state)
    assert "未找到" in out["answer"] and not out["citations"]


@case("真实 MongoStore，模拟 MongoClient")
def save_session():
    state = {
        **SESSION,
        **SEARCH,
        **RECALL,
        "relevant": True,
        "query": Q,
        "answer": "起存金额为 3700 元 [1]。",
        "citations": [CITE],
        "fused_docs": [dict(A, rrf_score=0.032)],
        "reranked_docs": [A, WEB],
        "filtered_docs": [A],
    }
    with patch.object(chat_store, "MongoClient") as client:
        messages = fake_db(client)
        out = call(nodes.save_session, state)
        messages.insert_many.assert_called_once()
        pair = messages.insert_many.call_args.args[0]
        assert [m["role"] for m in pair] == ["user", "assistant"]
        assert pair[1]["trace"] == out["trace"] and pair[1]["citations"] == [CITE]
        assert out["trace"]["branch"] == "generate" and out["trace"]["kept"] == 1
        report["saved_roles"] = [m["role"] for m in pair]


@case("离线回归，直接解析百炼 pages 并检查已有 results 格式")
def mcp_pages_control():
    from types import SimpleNamespace

    from api.services import web_search

    pages = [
        dict(title=f"样例{i}", snippet=f"模拟文本{i}", url=f"https://example.org/{i}")
        for i in range(5)
    ]

    def respond(key):
        text = json.dumps({key: pages}, ensure_ascii=False)
        return SimpleNamespace(
            structuredContent=None, content=[SimpleNamespace(type="text", text=text)]
        )

    for key in ("pages", "results"):
        assert list(web_search._items(respond(key).content[0].text)) == pages
    assert list(web_search._items({"data": {"pages": pages}})) == pages
    assert not list(web_search._items({"pages": []}))
    with patch.object(web_search, "_call", return_value=respond("pages")):
        out = call(nodes.mcp_web_search, {"rewritten_query": "模拟查询"})
    expected = pages[: cfg.retrieve.mcp_web_top_k]
    assert len(out["web_docs"]) == len(expected)
    for doc, page in zip(out["web_docs"], expected, strict=True):
        assert doc["title"] == page["title"] and doc["url"] == page["url"]
        assert doc["content"] == page["snippet"]


@case("模拟两路向量降级、网络成功但零条")
def fusion_empty():
    out = call(
        nodes.fusion,
        {
            "hybrid_docs": [],
            "hybrid_error": "AssertionError",
            "hyde_docs": [],
            "hyde_error": "AssertionError",
            "web_docs": [],
        },
    )
    assert out == {"fused_docs": [], "candidates": []}
