"""第一阶段结构图谱。外部服务均用替身，不写入部署环境。"""

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from api import graph_backfill
from api.core.config import settings
from api.core.progress import reset_emitter, set_emitter
from api.core.security import CurrentUser, get_current_user
from api.graphs.ingest import nodes as ingest
from api.graphs.retrieval import nodes
from api.main import app
from api.services import graph_store, retrieval
from api.services.graph_structure import build_structure
from api.services.markdown import chunk_markdown


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings.chunk, "min_size", 20)
    monkeypatch.setattr(settings.chunk, "max_size", 60)
    monkeypatch.setattr(settings.chunk, "overlap", 5)
    monkeypatch.setattr(settings.neo4j, "seed_top_k", 1)
    monkeypatch.setattr(settings.neo4j, "expand_top_k", 2)


def structure(text):
    links = []
    chunks = chunk_markdown(text, "示例", links=links)
    assert chunks == chunk_markdown(text, "示例")
    return build_structure("doc", "batch", "示例.md", "banking", links, len(chunks))


def test_articles_survive_both_merge_and_split():
    data = structure("# 第一章 要求\n第一条 甲。\n第二条 乙。\n第三条 " + "长" * 140)
    articles = [n for n in data.nodes if n["kind"] == "Article"]
    assert [a["title"] for a in articles] == ["第一条", "第二条", "第三条"]
    chunks = [
        [e["end"] for e in data.edges if e["start"] == a["key"] and e["rel"] == "HAS_CHUNK"]
        for a in articles
    ]
    assert chunks[0] == chunks[1] == ["doc:batch:0"]
    assert len(chunks[2]) == 3
    assert sum(e["rel"] == "NEXT" for e in data.edges) == 2
    assert len({n["key"] for n in data.nodes}) == len(data.nodes)


def test_same_document_references_only():
    data = structure(
        "第一条 按照本法第三条和第三条执行，参照《其他法》第二条。"
        "\n第二条 适用。\n第三条 参照第四条。\n第四条 重号。\n第四条 重号。"
    )
    refs = [e for e in data.edges if e["rel"] == "REFERENCES"]
    titles = {n["key"]: n["title"] for n in data.nodes}
    assert [(titles[r["start"]], titles[r["end"]]) for r in refs] == [("第一条", "第三条")]


@pytest.mark.parametrize(
    ("citation", "targets"),
    [
        ("本办法第十八条至第二十四条、第二十一条", [18, 19, 20, 21, 22, 23, 24]),
        ("第十八条 至 二十条、第二十二条—第二十四条", [18, 19, 20, 22, 23, 24]),
        ("《其他法》第十八条至第二十四条，本办法第二十条到第二十二条", [20, 21, 22]),
        ("第二十二条第（三）项至第（六）项", [22]),
        ("第二十四条至第十八条", [18, 24]),
        ("第十八条至第二十五条", [18]),
        ("第十八条至第十八条", [18]),
        ("第十八条至第二十四条之一", [18]),
    ],
)
def test_reference_ranges(citation, targets):
    names = ["十八", "十九", "二十", "二十一", "二十二", "二十三", "二十四"]
    labels = {i: f"第{name}条" for i, name in enumerate(names, 18)}
    body = "\n".join(f"{label} 正文。" for label in labels.values())
    data = structure(f"{body}\n第四十一条 违反{citation}规定。")
    titles = {n["key"]: n["title"] for n in data.nodes}
    pairs = [(titles[e["start"]], titles[e["end"]]) for e in data.edges if e["rel"] == "REFERENCES"]
    assert sorted(pairs) == sorted(("第四十一条", labels[i]) for i in targets)


def test_reference_range_uses_existing_articles_without_self_or_ambiguous_endpoint():
    data = structure(
        "第1条 内容。\n第1条之一 内容。\n第2条 适用第1条至第3条。\n第3条 内容。"
        "\n第4条 内容。\n第4条 重号。\n第5条 适用第1条至第4条。"
    )
    titles = {n["key"]: n["title"] for n in data.nodes}
    assert [
        (titles[e["start"]], titles[e["end"]]) for e in data.edges if e["rel"] == "REFERENCES"
    ] == [("第2条", "第1条"), ("第2条", "第1条之一"), ("第2条", "第3条"), ("第5条", "第1条")]


def test_chapters_and_media():
    data = structure("# 公告\n## 说明\n第一条 图示\n![示意](a.png)\n\n后文")
    assert len([n for n in data.nodes if n["kind"] == "Chapter"]) == 2
    assert len([n for n in data.nodes if n["kind"] == "Article"]) == 1
    assert len([e for e in data.edges if e["rel"] == "HAS_CHUNK"]) == 3


def test_backfill_verifies_existing_batch_and_content(tmp_path):
    path = tmp_path / "样本.enriched.md"
    path.write_text("第三条 内容", encoding="utf-8")
    rows = [
        dict(
            doc_id="doc",
            import_id=tmp_path.name,
            file_name="样本.pdf",
            domain="insurance",
            **chunk_markdown("第三条 内容", "样本")[0],
        )
    ]
    assert graph_backfill.prepare(path, rows).document["domain"] == "insurance"
    for fields in ({"content": "已更改"}, {"chunk_index": 5}, {"import_id": "wrong"}):
        with pytest.raises(ValueError):
            graph_backfill.prepare(path, [{**rows[0], **fields}])


def test_backfill_requires_unique_active_version():
    client = Mock()
    doc = {"doc_id": "doc", "import_id": "v2"}
    client.query.side_effect = [[doc], []]
    graph_backfill.verify_active(client, doc)
    for results in ([[]], [[{"import_id": "v1"}]], [[doc], [{"import_id": "v1"}]]):
        client.query.side_effect = results
        with pytest.raises(graph_backfill.Mismatch):
            graph_backfill.verify_active(client, doc)


def test_backfill_dry_run_and_apply(tmp_path, monkeypatch):
    task = "t-" + "a" * 32
    directory = tmp_path / "md" / task
    directory.mkdir(parents=True)
    (directory / "示例.enriched.md").write_text("第一条 正文", encoding="utf-8")
    client = Mock()
    monkeypatch.setattr(settings.milvus, "uri", "test")
    monkeypatch.setattr(settings.neo4j, "enabled", True)
    monkeypatch.setattr(graph_backfill, "MilvusClient", Mock(return_value=client))
    replace = Mock()
    monkeypatch.setattr(graph_store, "replace", replace)
    for flags in ([], ["--apply"]):
        monkeypatch.setattr("sys.argv", ["graph_backfill", "--task", task, *flags])
        doc = dict(import_id=task, file_name="示例.md", doc_id="doc", domain="banking")
        client.query_iterator.return_value.next.side_effect = [
            [{**doc, **chunk_markdown("第一条 正文", "示例")[0]}],
            [],
        ]
        client.query.side_effect = [[doc], []]
        assert graph_backfill.main() == 0
        assert replace.call_count == len(flags)
    assert replace.call_args.args[0].document["import_id"] == task
    client.insert.assert_not_called()
    client.delete.assert_not_called()


def test_graph_failure_keeps_vector_import(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.neo4j, "enabled", True)
    path = tmp_path / "doc.md"
    path.write_text("第一条 说明。", encoding="utf-8")
    state = dict(
        file_name=path.name,
        enriched_md_path=str(path),
        task_id="t",
        domain="banking",
        stored_count=1,
        doc_id="doc",
    )
    state.update(ingest.chunk(state))
    monkeypatch.setattr(graph_store, "replace", Mock(side_effect=RuntimeError("secret")))
    events = []
    token = set_emitter(events.append)
    try:
        state.update(ingest.store_graph(state))
    finally:
        reset_emitter(token)
    assert state["stored_count"] == 1 and path.exists() and "error" not in state
    assert "secret" not in state["graph_error"]
    assert [e.data["status"] for e in events] == ["running", "failed"]


def test_candidate_expansion_and_provenance(monkeypatch):
    doc = dict(
        doc_id="doc",
        import_id="batch",
        chunk_index=0,
        chunk_id="1",
        domain="banking",
        source="local",
        title="来源",
        content="原文",
        score=0.9,
    )
    path = dict(seed="doc:batch:0", relation="REFERENCES", from_title="第一条", to_title="第三条")
    related = Mock(
        return_value=[
            dict(path=path, key="doc:batch:2", position=2),
            dict(path=path, key="doc:old:3", position=3),
        ]
    )
    monkeypatch.setattr(graph_store, "related", related)
    extra = {**doc, "chunk_index": 2, "chunk_id": "3"}
    fetch = Mock(return_value={"doc:batch:2": extra})
    monkeypatch.setattr(retrieval, "fetch_chunks", fetch)
    web = {"source": "web"}
    out = nodes.graph_expand({"fused_docs": [doc], "web_docs": [web]})
    fetch.assert_called_once_with([("doc", "batch", 2, "banking")])
    assert out["candidates"] == [doc, {**extra, "graph_path": path}, web]
    prompt = nodes.build_prompt({"filtered_docs": out["graph_docs"]})
    assert prompt["citations"][0]["graph_path"] == path
    related.side_effect = RuntimeError("secret")
    out = nodes.graph_expand({"fused_docs": [doc], "web_docs": [web]})
    assert out["candidates"] == [doc, web] and out["graph_error"] == "RuntimeError"


def test_graph_api_permission_and_disabled(monkeypatch):
    with TestClient(app) as client:
        url = "/api/graph/search"
        assert client.get(url).status_code == 401
        user = CurrentUser("id", "user", ["login"])
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
        assert client.get(url).status_code == 403
        user.permissions.append("retrieve")
        assert client.get(url).status_code == 503
        monkeypatch.setattr(settings.neo4j, "enabled", True)
        assert client.get(url + "?domain=invalid").status_code == 422
        monkeypatch.setattr(graph_store, "search", Mock(side_effect=RuntimeError("secret")))
        response = client.get(url)
        assert response.status_code == 503 and "secret" not in response.text
        monkeypatch.setattr(
            graph_store,
            "neighborhood",
            Mock(
                return_value={
                    "center": dict(
                        kind="Chunk",
                        key="doc:batch:0",
                        doc_id="doc",
                        import_id="batch",
                        position=0,
                        domain="banking",
                    )
                }
            ),
        )
        monkeypatch.setattr(retrieval, "fetch_chunks", Mock(return_value={}))
        assert "warning" in client.get("/api/graph/neighbors?key=doc:batch:0").json()
