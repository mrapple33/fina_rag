"""导入流程节点。

骨架阶段：每个节点只打日志，不做任何真实 IO。
后续实现时在每个函数体内替换为真实逻辑，函数签名与返回结构保持不变。
"""

from __future__ import annotations

from pathlib import Path

from api.core.config import settings
from api.core.logging import get_logger
from api.core.progress import tracked
from api.graphs.ingest.state import IngestState

logger = get_logger(__name__)

FINANCE_DOMAINS = ("banking", "securities", "insurance")


@tracked("save_file")
def save_file(state: IngestState) -> IngestState:
    """原始文件按扩展名分流暂存到 {STORAGE_ROOT}/{ext}/。"""
    ext = state["file_ext"]
    target_dir = settings.storage.root / ext
    target = target_dir / state["file_name"]
    logger.info("待实现：暂存文件 -> %s", target)
    logger.info("待实现：校验扩展名 %s 是否在 %s 内", ext, settings.storage.allowed_extensions)
    logger.info("待实现：校验文件大小不超过 %d MB", settings.storage.max_size_mb)
    return {**state, "raw_path": str(target)}


@tracked("convert_mineru")
def convert_mineru(state: IngestState) -> IngestState:
    """pdf / docx / doc 走 MinerU 转换为 md；md 直接跳过。"""
    ext = state["file_ext"]
    if ext == "md":
        logger.info("上传本身即为 md，跳过 MinerU")
        return {**state, "md_path": state["raw_path"]}

    logger.info("待实现：调用 MinerU %s 提交任务", settings.mineru.base_url or "<未配置>")
    logger.info(
        "待实现：轮询间隔 %.1fs，超时 %.0fs，模型版本 %s",
        settings.mineru.poll_interval_seconds,
        settings.mineru.timeout_seconds,
        settings.mineru.model_version,
    )
    logger.info("待实现：下载结果 zip 并安全解压，md 落到 %s", settings.storage.root / "md")
    md_name = f"{Path(state['file_name']).stem}.md"
    return {**state, "md_path": str(settings.storage.root / "md" / md_name)}


@tracked("process_media")
def process_media(state: IngestState) -> IngestState:
    """扫描 md 中的图片与表格，分别生成摘要并回填，另存为新的 md。"""
    logger.info("待实现：扫描 %s 中的图片占位符", state["md_path"])
    logger.info(
        "待实现：上传图片到 MinIO %s/%s",
        settings.minio.endpoint or "<未配置>",
        settings.minio.bucket,
    )
    logger.info("待实现：调用视觉模型 %s 生成图片摘要", settings.vlm.model or "<未配置>")
    logger.info("待实现：调用 LLM %s 生成表格摘要", settings.llm.model or "<未配置>")
    logger.info("待实现：回填摘要与 MinIO url，另存为 <原名>.enriched.md")
    return {**state, "enriched_md_path": f"{Path(state['md_path']).with_suffix('')}.enriched.md"}


@tracked("classify_domain")
def classify_domain(state: IngestState) -> IngestState:
    """调用 LLM 判定文档领域，只允许银行 / 证券 / 保险。

    注意：领域不符时不在这里抛 Python 异常。异常一旦抛出，langgraph 会直接中断流程，
    清理节点就没机会执行，文件会残留。这里改为把 domain 置为 other，由条件边
    路由到 cleanup 节点删除文件，再由路由层向用户抛出任务失败。
    """
    logger.info("待实现：调用 LLM %s 判定领域", settings.llm.model or "<未配置>")
    logger.info("待实现：候选领域 %s", ", ".join(FINANCE_DOMAINS))
    # 骨架阶段固定判定为银行，便于跑通主流程
    return {**state, "domain": "banking"}


@tracked("cleanup")
def cleanup(state: IngestState) -> IngestState:
    """领域不符时删除本流程涉及的所有文件。"""
    logger.info("待实现：删除原始文件 %s", state.get("raw_path"))
    logger.info("待实现：删除转换后的 md %s", state.get("md_path"))
    logger.info("待实现：删除回填后的 md %s", state.get("enriched_md_path"))
    logger.info("待实现：删除 MinerU 解压出的临时目录")
    reason = f"文档不属于银行/证券/保险任一领域（判定结果：{state.get('domain')}）"
    return {**state, "error": reason}


@tracked("chunk")
def chunk(state: IngestState) -> IngestState:
    """递归切块。表格作为原子块不拆散。"""
    logger.info(
        "待实现：递归切块 min=%d max=%d overlap=%d",
        settings.chunk.min_size,
        settings.chunk.max_size,
        settings.chunk.overlap,
    )
    logger.info("待实现：分隔符顺序 %s", settings.chunk.separators)
    logger.info("待实现：表格整体保留为原子块，超出 max 也不拆分")
    return {**state, "chunks": []}


@tracked("embed_store")
def embed_store(state: IngestState) -> IngestState:
    """BGE-M3 混合向量化后写入 Milvus。"""
    logger.info(
        "待实现：加载 BGE-M3 %s device=%s fp16=%s",
        settings.bge_m3.model_path or "<未配置>",
        settings.bge_m3.device,
        settings.bge_m3.fp16,
    )
    logger.info("待实现：按 batch=%d 生成 dense(%d) + sparse 向量",
                settings.bge_m3.batch_size, settings.milvus.dense_dim)
    logger.info(
        "待实现：写入 Milvus %s / %s，domain=%s 作为 partition key",
        settings.milvus.uri or "<未配置>",
        settings.milvus.collection,
        state.get("domain"),
    )
    logger.info("待实现：按 doc_id 先删后插，保证重复导入幂等")
    return {**state, "stored_count": 0}


def route_by_domain(state: IngestState) -> str:
    """条件边：领域合规进入切块，否则进入清理。"""
    return "chunk" if state.get("domain") in FINANCE_DOMAINS else "cleanup"
