import asyncio
import hashlib
import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from zipfile import ZipFile

import httpx
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pymilvus import DataType, MilvusClient

from api.core.config import settings
from api.main import app
from api.services import ingest_models, media, mineru, vector_store
from api.services.markdown import chunk_markdown
from api.services.task_registry import _execute, registry


def test_admin_seed_and_login_permission():
    sql = Path("init_postgresql.sql").read_text(encoding="utf-8")
    digest = next(part for part in sql.split("'") if part.startswith("$argon2id$"))
    assert PasswordHasher().verify(digest, "admin123")
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin123", "permissions": ["import"]},
        )
        assert response.status_code == 403


def _zip(entries):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return data.getvalue()


def test_mineru_http_flow(tmp_path, monkeypatch):
    cfg = settings.mineru
    monkeypatch.setattr(cfg, "api_token", "test")
    monkeypatch.setattr(cfg, "base_url", "https://api.test/api/v4")
    monkeypatch.setattr(cfg, "poll_interval_seconds", 0)
    states = iter(["running", "done"])
    raw = tmp_path / "报告.docx"
    raw.write_bytes(b"docx")

    def handle(req):
        if req.url.host != "api.test":
            assert "authorization" not in req.headers
            if req.method == "PUT":
                assert req.content == b"docx"
                return httpx.Response(200)
            return httpx.Response(
                200, content=_zip({"files/full.md": "正文", "files/img/a.png": b"p"})
            )
        assert req.headers["authorization"] == "Bearer test"
        if req.method == "POST":
            assert req.url.path == "/api/v4/file-urls/batch"
            assert json.loads(req.content)["files"] == [{"name": raw.name}]
            data = {"batch_id": "b", "file_urls": ["https://objects.test/input"]}
        else:
            assert req.url.path == "/api/v4/extract-results/batch/b"
            data = {
                "extract_result": [
                    {"state": next(states), "full_zip_url": "https://objects.test/output"}
                ]
            }
        return httpx.Response(200, json={"code": 0, "data": data})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client)
    md = asyncio.run(mineru.convert(raw, tmp_path / "output"))
    assert md.name == "报告.md" and md.read_text(encoding="utf8") == "正文"
    assert (md.parent / "img/a.png").exists()


@pytest.mark.parametrize("name", ["../outside", r"..\outside", "/absolute", "C:/outside"])
def test_mineru_rejects_invalid_paths(name, tmp_path):
    with pytest.raises(ValueError, match="非法路径"):
        mineru.extract_markdown(io.BytesIO(_zip({name: b"bad"})), tmp_path / "output")
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize(
    "answer,domain",
    [
        ('{"domain":"other"}', "other"),
        ('```json\n{"domain":"insurance"}\n```', "insurance"),
        ("{}", None),
    ],
)
def test_domain_response(answer, domain, monkeypatch):
    monkeypatch.setattr(ingest_models, "complete", AsyncMock(return_value=answer))
    if domain:
        assert asyncio.run(ingest_models.classify("文档", "正文")) == domain
    else:
        with pytest.raises(ValueError, match="文档领域"):
            asyncio.run(ingest_models.classify("文档", "正文"))


def test_media_and_atomic_chunks(tmp_path, monkeypatch):
    md = tmp_path / "示例.md"
    md.write_text(
        "# 银行\n## 利率\n上文\n![利率图](a.png)\n下文\n\n"
        "| 年份 | 利率 |\n|---|---|\n| 2024 | 3% |\n\n"
        "<table><tr><td>一百万元</td></tr></table>\n",
        encoding="utf8",
    )
    (tmp_path / "a.png").write_bytes(b"test")
    storage = Mock()
    storage.bucket_exists.return_value = False
    monkeypatch.setattr(media, "_storage", lambda: storage)

    async def complete(client, prompt, image_url=None):
        if image_url:
            assert "上文" in prompt and "下文" in prompt
            assert image_url.startswith("data:image/png;base64,")
            return "图中利率"
        return "表中利率"

    monkeypatch.setattr(media, "complete", complete)
    monkeypatch.setattr(settings.chunk, "max_size", 12)
    monkeypatch.setattr(settings.chunk, "min_size", 4)
    monkeypatch.setattr(settings.chunk, "overlap", 2)
    keys = []
    output = asyncio.run(media.enrich(md, "doc", "task", keys))
    assert output.name == "示例.enriched.md" and len(keys) == 1
    storage.make_bucket.assert_called_once()
    storage.put_object.assert_called_once()
    chunks = chunk_markdown(output.read_text(encoding="utf8"), "示例")
    assert all(c["title"] == "利率" and c["parent_title"] == "银行" for c in chunks)
    assert [c["kind"] for c in chunks] == ["text", "image", "text", "table", "table"]
    assert "s3://" in chunks[1]["content"] and chunks[1]["vector_text"] == "图中利率"
    assert "| 2024 | 3% |" in chunks[3]["content"]
    assert "</table>" in chunks[4]["content"]
    for row in chunks[3:]:
        assert "表格摘要" in row["content"] and row["vector_text"] == "表中利率"


def test_plain_chunks_overlap_and_limits(monkeypatch):
    monkeypatch.setattr(settings.chunk, "max_size", 10)
    monkeypatch.setattr(settings.chunk, "min_size", 4)
    monkeypatch.setattr(settings.chunk, "overlap", 2)
    chunks = chunk_markdown("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "报告")
    assert [c["content"] for c in chunks] == ["ABCDEFGHIJ", "IJKLMNOPQR", "QRSTUVWXYZ"]
    with pytest.raises(ValueError, match="正文"):
        chunk_markdown("# 仅标题", "报告")


@pytest.fixture
def milvus(monkeypatch):
    client = Mock()
    client.has_collection.return_value = False
    client.insert.side_effect = lambda **kwargs: {"insert_count": len(kwargs["data"])}
    monkeypatch.setattr(settings.milvus, "uri", "http://test.invalid")
    monkeypatch.setattr(settings.milvus, "dense_dim", 2)
    monkeypatch.setattr(settings.bge_m3, "batch_size", 1)
    model = Mock()
    model.encode.return_value = {"dense_vecs": [[0.4, 0.5]], "lexical_weights": [{"8": 0.3}]}
    monkeypatch.setattr(vector_store, "_model", lambda *args: model)
    monkeypatch.setattr(MilvusClient, "__new__", staticmethod(lambda *args, **kwargs: client))
    return client


def _run(tmp_path, body):
    task = registry.create("测试.md")
    raw = tmp_path / f"{task.task_id}.tmp"
    raw.write_bytes(body.encode())
    _execute(
        task,
        {
            "task_id": task.task_id,
            "file_name": task.file_name,
            "file_ext": "md",
            "temp_path": str(raw),
        },
    )
    assert task.finished and not raw.exists()
    return task


def test_import_and_reimport(tmp_path, milvus, monkeypatch):
    monkeypatch.setattr(ingest_models, "classify", AsyncMock(return_value="securities"))
    body = "# 证券\n股票\n## 债券\n利率"
    first = _run(tmp_path, body)
    assert first.status == "completed" and first.result["stored_count"] == 2
    assert first.events[-1].data["stored_count"] == 2
    assert [c[0] for c in milvus.method_calls][:5] == [
        "has_collection",
        "create_collection",
        "insert",
        "insert",
        "delete",
    ]
    args = milvus.create_collection.call_args.kwargs
    schema = args["schema"]
    schema.verify()
    fields = {f.name: f.dtype for f in schema.fields}
    assert fields["dense_vector"] == DataType.FLOAT_VECTOR
    assert fields["sparse_vector"] == DataType.SPARSE_FLOAT_VECTOR
    assert schema.partition_key_field.name == "domain"
    assert {x.field_name for x in args["index_params"]} >= {"dense_vector", "sparse_vector"}
    row = milvus.insert.call_args.kwargs["data"][0]
    assert row["file_name"] == "测试.md" and row["domain"] == "securities"
    assert row["dense_vector"] == [0.4, 0.5] and row["sparse_vector"] == {8: 0.3}
    assert row["content"] == "利率" and row["parent_title"] == "证券"
    assert row["doc_id"] == hashlib.sha256(body.encode()).hexdigest()

    milvus.has_collection.return_value = True
    milvus.describe_collection.return_value = schema.to_dict()
    second = _run(tmp_path, body)
    assert second.status == "completed"
    milvus.create_collection.assert_called_once()
    assert second.result["doc_id"] == first.result["doc_id"]
    assert f'import_id != "{second.task_id}"' in milvus.delete.call_args.kwargs["filter"]


def test_wrong_existing_schema_no_writes(milvus):
    milvus.has_collection.return_value = True
    milvus.describe_collection.return_value = {"fields": []}
    with pytest.raises(ValueError, match="结构不兼容"):
        vector_store.ensure_collection(milvus)
    milvus.create_collection.assert_not_called()
    milvus.insert.assert_not_called()
    milvus.delete.assert_not_called()


def test_partial_insert_rolls_back_this_batch(tmp_path, milvus, monkeypatch):
    monkeypatch.setattr(ingest_models, "classify", AsyncMock(return_value="banking"))
    milvus.insert.side_effect = [{"insert_count": 1}, {"insert_count": 0}]
    task = _run(tmp_path, "# 银行\n存款\n## 产品\n理财")
    assert task.status == "failed" and task.events[-1].event == "error"
    assert milvus.delete.call_args.kwargs["filter"] == f'import_id == "{task.task_id}"'
    assert not list(tmp_path.rglob("*.md"))


def test_media_failure_cleans_objects_and_files(tmp_path, monkeypatch):
    storage = Mock()
    monkeypatch.setattr(media, "_storage", lambda: storage)
    monkeypatch.setattr(media, "complete", AsyncMock(side_effect=ValueError("图片摘要失败")))
    task = _run(tmp_path, "![图](data:image/png;base64,dGVzdA==)")
    assert task.status == "failed" and not list(tmp_path.rglob("*.md"))
    storage.remove_object.assert_called_once()
    assert task.task_id in storage.remove_object.call_args.args[1]


def test_empty_import_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_models, "classify", AsyncMock(return_value="banking"))
    monkeypatch.setattr(vector_store, "write_chunks", lambda *_: 0)
    task = _run(tmp_path, "存款")
    assert task.status == "failed" and "入库数量" in task.error
    assert not list(tmp_path.rglob("*.md"))


def test_finalize_error_retains_new_files(tmp_path, monkeypatch, milvus):
    monkeypatch.setattr(ingest_models, "classify", AsyncMock(return_value="banking"))
    milvus.delete.side_effect = TimeoutError()
    task = _run(tmp_path, "存款利率")
    assert task.status == "failed" and "清理未确认" in task.error
    assert list(tmp_path.rglob("*.enriched.md"))
    milvus.delete.assert_called_once()


def test_rejected_upload_does_not_leave_temp_files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.storage, "max_size_mb", 1)
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    with TestClient(app) as client:
        token = client.post(
            "/api/auth/login", json={"username": "admin", "password": "admin123"}
        ).json()["token"]
        for data, code in [(b"", 400), (b"x" * (1024**2 + 1), 413)]:
            res = client.post(
                "/api/ingest/upload",
                files={"file": ("file.md", data)},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert res.status_code == code
            assert not list(tmp_path.iterdir())


def test_llm_and_vlm_http_requests(monkeypatch):
    for service, name in [(settings.vlm, "vision"), (settings.llm, "text")]:
        monkeypatch.setattr(service, "base_url", "https://model.test/v1/")
        monkeypatch.setattr(service, "model", name)
        monkeypatch.setattr(service, "api_key", name + "-key")

    def handle(req):
        body = json.loads(req.content)
        assert req.headers["authorization"] == "Bearer " + body["model"] + "-key"
        assert req.url.path == "/v1/chat/completions"
        content = body["messages"][0]["content"]
        if body["model"] == "vision":
            assert content[1]["image_url"]["url"].startswith("data:image/")
        else:
            assert content == "领域判定"
        return httpx.Response(200, json={"choices": [{"message": {"content": "模型响应"}}]})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            assert await ingest_models.complete(client, "领域判定") == "模型响应"
            assert (
                await ingest_models.complete(client, "图片摘要", "data:image/png;base64,QQ==")
                == "模型响应"
            )

    asyncio.run(exercise())


def test_out_of_domain_removes_private_image(tmp_path, monkeypatch):
    storage = Mock()
    monkeypatch.setattr(media, "_storage", lambda: storage)
    monkeypatch.setattr(media, "complete", AsyncMock(return_value="图片"))
    monkeypatch.setattr(ingest_models, "classify", AsyncMock(return_value="other"))
    task = _run(tmp_path, "![图](data:image/png;base64,dGVzdA==)")
    assert task.status == "failed" and "不属于" in task.error
    assert not list(tmp_path.rglob("*.md"))
    storage.remove_object.assert_called_once()
