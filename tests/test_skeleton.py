"""骨架冒烟测试：验证两张图能跑通、接口契约成立、权限门禁生效。"""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from api.main import app

ADMIN = {"username": "admin", "password": "admin123"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def ingest_stubs(monkeypatch, tmp_path):
    from api.services import ingest_models, mineru, vector_store

    async def convert(raw, target):
        path = target / "bank.md"
        path.write_text("# 银行\n存款业务说明。", encoding="utf-8")
        return path

    async def classify(title, text):
        return "banking"

    monkeypatch.setattr(mineru, "convert", convert)
    monkeypatch.setattr(ingest_models, "classify", classify)
    monkeypatch.setattr(vector_store, "write_chunks", lambda chunks, *_: len(chunks))


def login(client: TestClient, permissions: list[str] | None = None) -> dict:
    body = {**ADMIN, **({"permissions": permissions} if permissions is not None else {})}
    resp = client.post("/api/auth/login", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --------------------------------------------------------------------------- 认证
def test_login_returns_all_permissions_by_default(client: TestClient) -> None:
    data = login(client)
    assert data["user"]["username"] == "admin"
    assert set(data["user"]["permissions"]) == {"login", "retrieve", "import", "user:create"}


def test_login_can_override_permissions_for_mock(client: TestClient) -> None:
    data = login(client, permissions=["login", "retrieve"])
    assert data["user"]["permissions"] == ["login", "retrieve"]


def test_login_rejects_bad_password(client: TestClient) -> None:
    resp = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert resp.status_code == 401


def test_me_requires_token(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer bad"}).status_code == 401


def test_create_user_needs_authorizer_with_permission(client: TestClient) -> None:
    body = {
        "username": "alice",
        "password": "alice123",
        "authorizer_username": "admin",
        "authorizer_password": "admin123",
    }
    resp = client.post("/api/auth/users", json=body)
    assert resp.status_code == 201, resp.text
    # 新用户只有登录与检索权限
    assert resp.json()["permissions"] == ["login", "retrieve"]

    # 用户名重复
    assert client.post("/api/auth/users", json=body).status_code == 409

    # 授权账号密码错误
    bad = {**body, "username": "bob", "authorizer_password": "wrong"}
    assert client.post("/api/auth/users", json=bad).status_code == 403


def test_created_user_can_login_and_cannot_import(client: TestClient) -> None:
    token = login(client)["token"]
    client.post(
        "/api/auth/users",
        json={
            "username": "carol",
            "password": "carol123",
            "authorizer_username": "admin",
            "authorizer_password": "admin123",
        },
        headers=auth_headers(token),
    )

    data = client.post("/api/auth/login", json={"username": "carol", "password": "carol123"}).json()
    assert data["user"]["permissions"] == ["login", "retrieve"]

    # 无导入权限
    resp = client.get("/api/ingest/tasks", headers=auth_headers(data["token"]))
    assert resp.status_code == 403
    # 有检索权限
    resp = client.get("/api/chat/sessions", headers=auth_headers(data["token"]))
    assert resp.status_code == 200


# --------------------------------------------------------------------------- 导入
def test_upload_rejects_unsupported_extension(client: TestClient) -> None:
    token = login(client)["token"]
    resp = client.post(
        "/api/ingest/upload",
        files={"file": ("note.txt", io.BytesIO(b"hello"), "text/plain")},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400


def test_upload_runs_graph_and_streams_node_events(client: TestClient, ingest_stubs) -> None:
    token = login(client)["token"]
    resp = client.post(
        "/api/ingest/upload",
        files={"file": ("BANK-01.pdf", io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")},
        headers=auth_headers(token),
    )
    assert resp.status_code == 202, resp.text
    task_id = resp.json()["task_id"]

    with client.stream(
        "GET", f"/api/ingest/tasks/{task_id}/events", headers=auth_headers(token)
    ) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())

    expected = ("save_file", "convert_mineru", "process_media", "classify_domain", "chunk")
    for node in (*expected, "embed_store"):
        assert node in body, f"缺少节点事件 {node}"
    assert '"status": "running"' in body
    assert '"status": "done"' in body
    assert '"stored_count": 1' in body


# --------------------------------------------------------------------------- 检索
@pytest.fixture
def retrieval_stubs(monkeypatch):
    """隔离模型与 Milvus，保留图分支、融合、过滤、SSE 和会话层。"""
    from api.services import chat_models, retrieval

    def intent(query, history):
        return {"relevant": True, "domains": ["banking"], "rewritten_query": query}

    def search(text, domains, limit):
        return [
            {
                "chunk_id": "1",
                "source": "local",
                "title": "测试文档",
                "content": "存款保险示例",
                "score": 0.9,
            }
        ]

    monkeypatch.setattr(chat_models, "intent", intent)
    monkeypatch.setattr(chat_models, "ask", lambda prompt: "存款保险")
    monkeypatch.setattr(chat_models, "stream", lambda *args: iter(["示例", "回答 [1]"]))
    monkeypatch.setattr(retrieval, "search", search)
    monkeypatch.setattr(retrieval, "rerank", lambda query, docs: docs)


def test_stream_chat_emits_node_token_and_done(client: TestClient, retrieval_stubs) -> None:
    token = login(client)["token"]
    session = client.post("/api/chat/sessions", json={}, headers=auth_headers(token))
    assert session.status_code == 201
    session_id = session.json()["session_id"]

    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"session_id": session_id, "query": "存款保险条例的赔付上限是多少？"},
        headers=auth_headers(token),
    ) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())

    for node in ("load_session", "classify_intent", "hybrid_search", "hyde_search"):
        assert node in body, f"缺少节点事件 {node}"
    assert "mcp_web_search" in body
    # 主干应一路走到 generate
    assert "build_prompt" in body
    assert "generate" in body
    assert "event: token" in body
    assert "event: citation" in body
    assert "event: done" in body

    messages = client.get(
        f"/api/chat/sessions/{session_id}/messages", headers=auth_headers(token)
    ).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert len(messages[1]["citations"]) == 1


def test_sessions_are_scoped_to_user(client: TestClient) -> None:
    admin_token = login(client)["token"]
    created = client.post("/api/chat/sessions", json={}, headers=auth_headers(admin_token))
    session_id = created.json()["session_id"]

    client.post(
        "/api/auth/users",
        json={
            "username": "dave",
            "password": "dave1234",
            "authorizer_username": "admin",
            "authorizer_password": "admin123",
        },
    )
    dave_token = client.post(
        "/api/auth/login", json={"username": "dave", "password": "dave1234"}
    ).json()["token"]

    resp = client.get(f"/api/chat/sessions/{session_id}/messages", headers=auth_headers(dave_token))
    assert resp.status_code == 404


def test_delete_session(client: TestClient) -> None:
    token = login(client)["token"]
    created = client.post("/api/chat/sessions", json={}, headers=auth_headers(token))
    session_id = created.json()["session_id"]

    url = f"/api/chat/sessions/{session_id}"
    assert client.delete(url, headers=auth_headers(token)).status_code == 204
    assert client.delete(url, headers=auth_headers(token)).status_code == 404


# --------------------------------------------------------------------------- 领域不符分支
def test_non_finance_document_routes_to_cleanup(
    client: TestClient, monkeypatch, ingest_stubs, tmp_path
) -> None:
    """领域判定为 other 时应走 cleanup 分支并让任务失败。"""
    from api.graphs.ingest import nodes

    monkeypatch.setattr(
        nodes,
        "classify_domain",
        nodes.tracked("classify_domain")(lambda state: {**state, "domain": "other"}),
    )

    # 图在导入时已编译，需要重新编译以纳入被替换的节点
    import api.graphs.ingest.graph as graph_module

    rebuilt = graph_module.build_ingest_graph()
    monkeypatch.setattr(graph_module, "ingest_graph", rebuilt)
    import api.services.task_registry as registry_module

    monkeypatch.setattr(registry_module, "ingest_graph", rebuilt)

    token = login(client)["token"]
    resp = client.post(
        "/api/ingest/upload",
        files={"file": ("recipe.pdf", io.BytesIO(b"%PDF fake"), "application/pdf")},
        headers=auth_headers(token),
    )
    task_id = resp.json()["task_id"]

    with client.stream(
        "GET", f"/api/ingest/tasks/{task_id}/events", headers=auth_headers(token)
    ) as r:
        body = "".join(r.iter_text())

    assert "cleanup" in body
    assert "chunk" not in body
    assert "event: error" in body

    info = client.get(f"/api/ingest/tasks/{task_id}", headers=auth_headers(token)).json()
    assert info["status"] == "failed"
    assert not list(tmp_path.rglob("*.pdf"))
    assert not list(tmp_path.rglob("*.md"))


# --------------------------------------------------------------------------- 检索无结果分支
def test_empty_retrieval_routes_to_not_found(
    client: TestClient, monkeypatch, retrieval_stubs
) -> None:
    """断崖过滤后没有文档时应走 not_found，不调用生成 LLM。"""
    import api.graphs.retrieval.graph as graph_module
    import api.routers.chat as chat_module
    from api.graphs.retrieval import nodes

    monkeypatch.setattr(
        nodes,
        "cliff_filter",
        nodes.tracked("cliff_filter")(lambda state: {"filtered_docs": []}),
    )
    rebuilt = graph_module.build_retrieval_graph()
    monkeypatch.setattr(graph_module, "retrieval_graph", rebuilt)
    monkeypatch.setattr(chat_module, "retrieval_graph", rebuilt)

    token = login(client)["token"]
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"session_id": None, "query": "今天中午吃什么"},
        headers=auth_headers(token),
    ) as r:
        body = "".join(r.iter_text())

    assert "not_found" in body
    assert "generate" not in body
    assert "未找到" in body
