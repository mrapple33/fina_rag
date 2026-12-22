"""导入图在常驻 worker 的线程中执行，异步 HTTP 调用在节点返回前结束。"""

import asyncio
import hashlib
import shutil
from pathlib import Path

from api.core.config import settings
from api.core.logging import get_logger
from api.core.progress import tracked
from api.graphs.ingest.state import IngestState
from api.services import graph_store, ingest_models, media, mineru, vector_store
from api.services.graph_structure import build_structure
from api.services.markdown import chunk_markdown

FINANCE_DOMAINS = ("banking", "securities", "insurance")
logger = get_logger(__name__)


def _directory(state: IngestState, ext: str) -> Path:
    return settings.storage.root / ext / state["task_id"]


@tracked("save_file")
def save_file(state: IngestState) -> IngestState:
    source = Path(state["temp_path"])
    name = Path(state["file_name"]).name
    ext = state["file_ext"]
    if (
        not name
        or ext not in settings.storage.allowed_extensions
        or ext not in ("pdf", "doc", "docx", "md")
    ):
        raise ValueError("不支持的文件名或类型")
    if not 0 < source.stat().st_size <= settings.storage.max_size_mb * 1024**2:
        raise ValueError("文件内容为空或超出大小上限")
    with source.open("rb") as stream:
        doc_id = hashlib.file_digest(stream, "sha256").hexdigest()
    directory = _directory(state, ext)
    directory.mkdir(parents=True, exist_ok=False)
    target = directory / name
    shutil.move(source, target)
    return {"raw_path": str(target), "doc_id": doc_id}


@tracked("convert_mineru")
def convert_mineru(state: IngestState) -> IngestState:
    if state["file_ext"] == "md":
        return {"md_path": state["raw_path"]}
    target = _directory(state, "md")
    target.mkdir(parents=True, exist_ok=False)
    path = asyncio.run(mineru.convert(Path(state["raw_path"]), target))
    return {"md_path": str(path)}


@tracked("process_media")
def process_media(state: IngestState) -> IngestState:
    keys = state.get("image_keys", [])
    path = asyncio.run(
        media.enrich(Path(state["md_path"]), state["doc_id"], state["task_id"], keys)
    )
    return {"enriched_md_path": str(path), "image_keys": keys}


def _text(state: IngestState) -> str:
    return Path(state["enriched_md_path"]).read_text(encoding="utf-8")


@tracked("classify_domain")
def classify_domain(state: IngestState) -> IngestState:
    domain = asyncio.run(ingest_models.classify(state["file_name"], _text(state)))
    return {"domain": domain}


def discard_artifacts(state: IngestState) -> None:
    """只清理本次任务的目录和图片，避免同名文档互相覆盖。"""
    for ext in {state["file_ext"], "md"}:
        folder = _directory(state, ext)
        if folder.is_dir():
            shutil.rmtree(folder)
    media.remove_images(state.get("image_keys", []))


@tracked("cleanup")
def cleanup(state: IngestState) -> IngestState:
    discard_artifacts(state)
    return {"error": f"文档不属于银行/证券/保险任一领域（判定结果：{state.get('domain')}）"}


@tracked("chunk")
def chunk(state: IngestState) -> IngestState:
    if settings.neo4j.enabled:
        links = []
        chunks = chunk_markdown(_text(state), Path(state["file_name"]).stem, links=links)
        return {"chunks": chunks, "section_links": links}
    chunks = chunk_markdown(_text(state), Path(state["file_name"]).stem)
    return {"chunks": chunks}


@tracked("embed_store")
def embed_store(state: IngestState) -> IngestState:
    count = vector_store.write_chunks(
        state["chunks"], state["doc_id"], state["task_id"], state["file_name"], state["domain"]
    )
    if not count or count != len(state["chunks"]):
        raise ValueError("实际入库数量为零或与切块数量不一致")
    return {"stored_count": count}


@tracked("graph_store")
def store_graph(state: IngestState) -> IngestState:
    # 向量已提交。图谱故障绝不能进入上传文件的回滚分支。
    try:
        structure = build_structure(
            state["doc_id"],
            state["task_id"],
            state["file_name"],
            state["domain"],
            state["section_links"],
            state["stored_count"],
        )
        graph_store.replace(structure)
        return {"graph_count": len(structure.nodes) + 1}
    except Exception as exc:
        logger.warning("图谱待回填 %s (%s)", state["task_id"], type(exc).__name__)
        return {"graph_error": "向量已入库，图谱写入失败，可执行回填"}


def route_by_domain(state: IngestState) -> str:
    return "chunk" if state.get("domain") in FINANCE_DOMAINS else "cleanup"
