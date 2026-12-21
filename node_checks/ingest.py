"""各用例在独立临时目录中重建输入。"""

import hashlib
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from api.graphs.ingest import nodes
from api.services import media, vector_store

from .check import DATA, ROOT, Skip, call, case, cfg, report, watch_encoder

BANK = (DATA / "bank.md").read_bytes()
META = dict(task_id="node-demo", file_name="bank.md", file_ext="md")
DOC_ID = hashlib.sha256(BANK).hexdigest()


def workspace():
    folder = ROOT / "work"
    folder.mkdir(exist_ok=True)
    return TemporaryDirectory(dir=folder)


@case("本地临时文件")
def save_file():
    with workspace() as tmp, patch.object(cfg.storage, "root", Path(tmp)):
        source = Path(tmp) / "upload.tmp"
        source.write_bytes(BANK)
        out = call(nodes.save_file, {**META, "temp_path": str(source)})
        assert Path(out["raw_path"]).read_bytes() == BANK
        assert out["doc_id"] == DOC_ID and not source.exists()


@case("Markdown 直通")
def convert_mineru():
    path = str(DATA / "bank.md")
    assert call(nodes.convert_mineru, {**META, "raw_path": path}) == {"md_path": path}


@case("PDF 配置检查，缺少令牌时验证节点拒绝")
def mineru_pdf():
    if cfg.mineru.api_token:
        raise Skip("未启用真实文件上传")
    with workspace() as tmp, patch.object(cfg.storage, "root", Path(tmp)):
        path = Path(tmp) / "sample.pdf"
        path.write_bytes(b"%PDF-1.4\n%%EOF")
        try:
            call(
                nodes.convert_mineru,
                {**META, "file_ext": "pdf", "file_name": path.name, "raw_path": str(path)},
            )
        except ValueError as exc:
            if "MINERU_API_TOKEN" in str(exc):
                raise Skip("MINERU_API_TOKEN 为空，PDF / Word 转换不可用") from None
            raise
        raise AssertionError("缺少令牌却未阻止上传")


@case("真实 MinerU，仅上传单页虚构样本")
def mineru_live():
    import httpx

    if not cfg.mineru.api_token or cfg.mineru.base_url.rstrip("/") != "https://mineru.net/api/v4":
        raise Skip("需要配置 MinerU 官方 v4 地址和令牌")
    raw = DATA / "mineru_demo.pdf"
    doc_id = hashlib.sha256(raw.read_bytes()).hexdigest()
    if doc_id != "44f7d993c77101760e67467f8aac9c8888d5d98448ec7daaf41b1cad356523d9":
        raise Skip("样本已变化，未向 MinerU 上传文件")
    state = {
        "task_id": uuid4().hex,
        "doc_id": doc_id,
        "file_name": raw.name,
        "file_ext": "pdf",
        "raw_path": str(raw),
        "image_keys": [],
    }
    trace = report["http"] = []
    send = httpx.AsyncClient.send

    async def observe(client, request, **kwargs):
        # 透传真实请求。只记录阶段和状态，不保存令牌、签名链接或响应正文。
        step = {"POST": "create", "PUT": "upload"}.get(request.method)
        if not step:
            step = "download" if kwargs.get("stream") else "poll"
        event = {"step": step}
        trace.append(event)
        response = await send(client, request, **kwargs)
        event["status"] = response.status_code
        if step == "poll" and response.is_success:
            items = (response.json().get("data") or {}).get("extract_result", [])
            event["state"] = items[0].get("state") if items else None
        return response

    root = ROOT / "results" / "mineru"
    with patch.object(cfg.storage, "root", root), patch.object(httpx.AsyncClient, "send", observe):
        delta = call(nodes.convert_mineru, state)
    assert set(delta) == {"md_path"} and state == report["before"]
    md = Path(delta["md_path"])
    assert (
        md.is_relative_to(root / "md" / state["task_id"]) and md.name == raw.with_suffix(".md").name
    )
    content = md.read_text(encoding="utf-8")
    plain = re.sub(r"<[^>]*>|\s|[|,，]", "", content)
    expected = ["云帆银行", "YF7286", "晨帆计划370018个月", "远帆计划860024个月", "不自动续存"]
    report["checks"] = {item: item in plain for item in expected}
    assert all(report["checks"].values()), "请核对 Markdown 正文与表格"


def enrich(sample):
    with workspace() as tmp, patch.object(media, "_storage") as storage:
        bucket = storage.return_value
        bucket.bucket_exists.return_value = False
        path = Path(tmp) / sample
        path.write_bytes((DATA / sample).read_bytes())
        if sample == "image.md":
            (path.parent / "chart.png").write_bytes((DATA / "chart.png").read_bytes())
        out = call(
            nodes.process_media,
            {"task_id": "node-demo", "doc_id": DOC_ID, "md_path": str(path), "image_keys": []},
        )
        text = Path(out["enriched_md_path"]).read_text(encoding="utf-8")
        report["enriched"] = text
        if sample == "image.md":
            bucket.make_bucket.assert_called_once_with(cfg.minio.bucket)
            bucket.put_object.assert_called_once()
            assert len(out["image_keys"]) == 1
            assert out["image_keys"][0] in text and "图片摘要：" in text
            assert "100" in text and "200" in text
        else:
            bucket.put_object.assert_not_called()
            assert "表格摘要：" in text and "3700" in text.split("表格摘要：")[1].splitlines()[0]


@case("真实 LLM，模拟表格")
def media_table():
    enrich("table.md")


@case("真实 VLM，MinIO 写操作由内存替身接收")
def media_image():
    enrich("image.md")


@case("真实 LLM")
def classify_domain():
    out = call(nodes.classify_domain, {**META, "enriched_md_path": str(DATA / "bank.md")})
    assert out["domain"] == "banking" and nodes.route_by_domain(out) == "chunk"


@case("仅临时目录")
def cleanup():
    with workspace() as tmp, patch.object(cfg.storage, "root", Path(tmp)):
        path = Path(tmp) / "md" / META["task_id"]
        path.mkdir(parents=True)
        (path / "other.md").write_text("模拟游记", encoding="utf-8")
        state = {**META, "domain": "other", "image_keys": []}
        assert nodes.route_by_domain(state) == "cleanup"
        assert call(nodes.cleanup, state)["error"] and not path.exists()


@case("本地长文本和模拟摘要")
def chunk():
    with workspace() as tmp:
        path = Path(tmp) / "enriched.md"
        text = (
            BANK.decode()
            + "\n"
            + "".join(f"第{i}条说明，银行定期存款可到柜台办理。" for i in range(75))
        )
        text += "\n\n> 表格摘要：起存金额\n\n|名称|金额|\n|---|---|\n|云帆|3700|\n"
        text += "\n![图](s3://demo/chart.png)\n> 图片摘要：开户数对比\n"
        path.write_text(text, encoding="utf-8")
        chunks = call(nodes.chunk, {**META, "enriched_md_path": str(path)})["chunks"]
        report["lengths"] = [len(c["content"]) for c in chunks]
        bodies = [c["content"] for c in chunks if c["kind"] == "text"]
        assert len(bodies) > 1 and max(map(len, bodies)) <= cfg.chunk.max_size
        overlap = cfg.chunk.overlap
        if overlap:
            assert bodies[0][-overlap:] == bodies[1][:overlap]
        assert [c["vector_text"] for c in chunks[-2:]] == ["起存金额", "开户数对比"]
        assert all(c["chunk_index"] == i for i, c in enumerate(chunks))


@case("本地模拟规章，验证章节与相邻条文合并")
def chunk_clauses():
    path = DATA / "clauses.md"
    state = {**META, "file_name": path.name, "enriched_md_path": str(path)}
    chunks = call(nodes.chunk, state)["chunks"]
    report["sections"] = [(c["parent_title"], c["title"], len(c["content"])) for c in chunks]
    assert "mutated_inputs" not in report
    assert list(report["delta"]) == ["chunks"]
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert [(c["parent_title"], c["title"]) for c in chunks[1:]] == [
        ("第一章 总 则", "第一条、第二条"),
        ("第二章 支取", "第三条、第四条"),
        ("第三章 附则", "第五条"),
    ]
    assert chunks[0]["content"] == "模拟公告"
    assert all(c["content"] == c["vector_text"] for c in chunks)


@case("常驻 BGE-M3，多批次编码，模拟 Milvus 写入")
def embed_store():
    client = Mock()
    client.has_collection.return_value = False
    client.insert.side_effect = lambda **kwargs: {"insert_count": len(kwargs["data"])}
    bodies = (DATA / "embed_bank.md").read_text(encoding="utf-8").strip().split("\n\n")
    chunks = [
        dict(
            title="云帆定存",
            parent_title="模拟银行",
            kind="text",
            content=body,
            vector_text=body,
            chunk_index=i,
        )
        for i, body in enumerate(bodies)
    ]
    state = {
        "task_id": "node-demo",
        "file_name": "embed_bank.md",
        "file_ext": "md",
        "doc_id": hashlib.sha256((DATA / "embed_bank.md").read_bytes()).hexdigest(),
        "domain": "banking",
        "chunks": chunks,
    }
    # 保留 SDK 构造 schema 和索引的实现，禁止创建真实连接。
    with (
        watch_encoder(),
        patch.object(
            vector_store, "MilvusClient", wraps=vector_store.MilvusClient, return_value=client
        ),
    ):
        result = call(nodes.embed_store, state)
    client.create_collection.assert_called_once()
    client.delete.assert_called_once()
    batches = [c.kwargs["data"] for c in client.insert.call_args_list]
    assert [len(b) for b in batches] == [c["batch"] for c in report["embedding_calls"]]
    rows = [r for batch in batches for r in batch]
    assert [r["content"] for r in rows] == bodies
    assert result == {"stored_count": len(bodies)}
    report["dense_dim"] = [len(r["dense_vector"]) for r in rows]
    report["sparse_nnz"] = [len(r["sparse_vector"]) for r in rows]
    for row in rows:
        assert len(row["dense_vector"]) == cfg.milvus.dense_dim
        assert "vector_text" not in row and row["sparse_vector"]
        assert all(isinstance(k, int) for k in row["sparse_vector"])


@case("离线模拟 MinerU v4 上传、轮询、下载与解压")
def mineru_mock():
    import io
    from zipfile import ZipFile

    import httpx

    from api.services import mineru

    archive = io.BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("full.md", BANK)
    base = "https://example.invalid"
    steps = []

    def handler(req):
        path = req.url.path
        steps.append([req.method, path])
        if path == "/file-urls/batch":
            data = {"batch_id": "demo", "file_urls": [base + "/upload"]}
        elif path == "/upload":
            assert req.content.startswith(b"%PDF") and "Authorization" not in req.headers
            return httpx.Response(200)
        elif path == "/extract-results/batch/demo":
            data = {"extract_result": [{"state": "done", "full_zip_url": base + "/result.zip"}]}
        elif path == "/result.zip":
            assert "Authorization" not in req.headers
            return httpx.Response(200, content=archive.getvalue())
        else:
            raise AssertionError("出现未预期的请求")
        return httpx.Response(200, json={"code": 0, "data": data})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with (
        workspace() as tmp,
        patch.object(cfg.storage, "root", Path(tmp)),
        patch.multiple(cfg.mineru, api_token="fake-token", base_url=base),
        patch.object(mineru.httpx, "AsyncClient", return_value=client),
    ):
        source = Path(tmp) / "demo.pdf"
        source.write_bytes(b"%PDF-1.4\n%%EOF")
        result = call(
            nodes.convert_mineru,
            {**META, "file_ext": "pdf", "file_name": source.name, "raw_path": str(source)},
        )
        report["requests"] = steps
        assert Path(result["md_path"]).read_bytes() == BANK
        assert len(steps) == 4
