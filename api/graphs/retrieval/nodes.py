"""检索流程节点。

骨架阶段：每个节点只打日志，不做任何真实检索与模型调用。
三路检索节点各自捕获异常并降级为空结果，任一路失败都不影响其余两路。
"""

from __future__ import annotations

import time
from typing import Any

from api.core.config import settings
from api.core.logging import get_logger
from api.core.progress import emit, tracked
from api.core.sse import citation_event, token_event
from api.graphs.retrieval.state import RetrievalState

logger = get_logger(__name__)

FINANCE_DOMAINS = ("banking", "securities", "insurance")

# 骨架阶段的占位文档。检索结果为空时流程会走到 not_found 分支，
# build_prompt 与 generate 就永远跑不到，主流程演示不完整，
# 所以这里给一份占位数据让主干一路走到 generate。
# 真实实现接入 Milvus 后删除它。
_PLACEHOLDER_DOCS: list[dict[str, Any]] = [
    {
        "chunk_id": "placeholder-1",
        "content": "（骨架阶段占位文档）真实内容将在接入 Milvus 检索后替换。",
        "title": "占位文档",
        "source": "local",
        "url": None,
        "score": 0.9,
    }
]

# 骨架阶段模拟流式输出的分片长度
_TOKEN_CHUNK = 4
_TOKEN_DELAY = 0.03


def _stream_text(text: str) -> None:
    """骨架阶段模拟流式输出，用于验证前端增量渲染。"""
    for i in range(0, len(text), _TOKEN_CHUNK):
        emit(token_event(text[i : i + _TOKEN_CHUNK]))
        time.sleep(_TOKEN_DELAY)


@tracked("load_session")
def load_session(state: RetrievalState) -> RetrievalState:
    """从 MongoDB 加载该会话的最近若干条聊天记录。"""
    logger.info(
        "待实现：从 MongoDB %s/%s 加载会话 %s 的最近 %d 条消息",
        settings.mongo.uri or "<未配置>",
        settings.mongo.db,
        state["session_id"],
        settings.retrieve.history_limit,
    )
    return {"history": []}


@tracked("classify_intent")
def classify_intent(state: RetrievalState) -> RetrievalState:
    """调用 LLM 判断问题是否与银行/证券/保险相关，可多选领域。"""
    logger.info("待实现：调用 LLM %s 识别意图", settings.llm.model or "<未配置>")
    logger.info("待实现：候选领域 %s（可多选）", ", ".join(FINANCE_DOMAINS))
    # 骨架阶段固定走 RAG 分支，便于跑通主流程
    return {
        "relevant": True,
        "domains": ["banking"],
        "rewritten_query": state["query"],
    }


# --------------------------------------------------------------------------- 三路并行检索
@tracked("hybrid_search")
def hybrid_search(state: RetrievalState) -> RetrievalState:
    """混合向量检索：dense + sparse 加权后按 domain 过滤。"""
    try:
        logger.info(
            "待实现：Milvus %s/%s 混合检索 top_k=%d",
            settings.milvus.uri or "<未配置>",
            settings.milvus.collection,
            settings.retrieve.hybrid_top_k,
        )
        logger.info(
            "待实现：权重 dense=%.2f sparse=%.2f，partition key 过滤 domain=%s",
            settings.milvus.hybrid_dense_weight,
            settings.milvus.hybrid_sparse_weight,
            state.get("domains"),
        )
        return {"hybrid_docs": []}
    except Exception as exc:
        logger.exception("混合向量检索失败，降级为空结果")
        return {"hybrid_docs": [], "hybrid_error": str(exc)}


@tracked("hyde_search")
def hyde_search(state: RetrievalState) -> RetrievalState:
    """HyDE：先让 LLM 生成假想文档，再用它做向量检索。"""
    try:
        logger.info("待实现：调用 LLM %s 生成假想文档", settings.llm.model or "<未配置>")
        logger.info("待实现：用假想文档做向量检索 top_k=%d", settings.retrieve.hyde_top_k)
        return {"hyde_docs": []}
    except Exception as exc:
        logger.exception("HyDE 检索失败，降级为空结果")
        return {"hyde_docs": [], "hyde_error": str(exc)}


@tracked("mcp_web_search")
def mcp_web_search(state: RetrievalState) -> RetrievalState:
    """MCP web 检索。失败时降级为空结果，不影响两路向量检索。"""
    if not settings.mcp_web.enabled:
        logger.info("MCP web 检索未启用，跳过")
        return {"web_docs": []}

    try:
        logger.info(
            "待实现：连接 MCP %s %s",
            settings.mcp_web.transport,
            settings.mcp_web.server_url or "<未配置>",
        )
        logger.info(
            "待实现：调用工具 %s，top_k=%d",
            settings.mcp_web.tool_name or "<未配置>",
            settings.retrieve.mcp_web_top_k,
        )
        return {"web_docs": []}
    except Exception as exc:
        logger.exception("MCP web 检索失败，降级为空结果")
        return {"web_docs": [], "web_error": str(exc)}


# --------------------------------------------------------------------------- 融合
@tracked("fusion")
def fusion(state: RetrievalState) -> RetrievalState:
    """RRF 融合两路向量检索，并把 web 结果原顺序追加到候选集。

    web 结果不参与 RRF：它没有相关性分数，且本地知识库的权威性高于网络搜索，
    让它挤占本地文档的排名得不偿失。它仍然会进 rerank 参与排序与断崖过滤。
    """
    logger.info(
        "待实现：RRF 融合 hybrid(权重 %.2f) + hyde(权重 %.2f)，k=%d",
        settings.fusion.weight_hybrid,
        settings.fusion.weight_hyde,
        settings.fusion.rrf_k,
    )
    logger.info(
        "待实现：score = sum(weight / (k + rank))，按融合分降序取 top_k=%d",
        settings.fusion.top_k,
    )
    logger.info(
        "待实现：把 %d 条 web 结果原顺序追加到候选集尾部，标记 source=web",
        len(state.get("web_docs", [])),
    )
    return {"fused_docs": list(_PLACEHOLDER_DOCS), "candidates": list(_PLACEHOLDER_DOCS)}


# --------------------------------------------------------------------------- 重排与断崖
@tracked("rerank")
def rerank(state: RetrievalState) -> RetrievalState:
    """调用 reranker 对候选集重排序。"""
    logger.info(
        "待实现：调用 rerank 模型 %s 对 %d 条候选打分",
        settings.rerank.model or "<未配置>",
        len(state.get("candidates", [])),
    )
    logger.info("待实现：instruct=%s", settings.rerank.instruct or "<未配置>")
    return {"reranked_docs": list(_PLACEHOLDER_DOCS)}


@tracked("cliff_filter")
def cliff_filter(state: RetrievalState) -> RetrievalState:
    """断崖检测：绝对下限 + 相邻绝对分差 + 相邻相对分差，三者命中其一即截断。"""
    logger.info(
        "待实现：绝对下限 min_score=%.2f，相邻绝对分差 abs_gap=%.2f，相邻相对分差 rel_gap=%.2f",
        settings.rerank.min_score,
        settings.rerank.abs_gap,
        settings.rerank.rel_gap,
    )
    logger.info(
        "待实现：保底 min_docs=%d，最多 top_n=%d",
        settings.rerank.min_docs,
        settings.rerank.top_n,
    )
    return {"filtered_docs": list(_PLACEHOLDER_DOCS)}


# --------------------------------------------------------------------------- 生成
@tracked("build_prompt")
def build_prompt(state: RetrievalState) -> RetrievalState:
    """取重排后的前 top_n 篇拼成上下文。"""
    logger.info("待实现：取前 %d 篇文档拼装上下文", settings.rerank.top_n)
    logger.info("待实现：每篇标注来源编号，web 来源附带原始链接")
    return {"context": ""}


@tracked("generate")
def generate(state: RetrievalState) -> RetrievalState:
    """调用 LLM 流式生成答案，并推送引用来源。"""
    logger.info("待实现：调用 LLM %s 流式生成", settings.llm.model or "<未配置>")

    citations = _build_citations(state.get("filtered_docs", []))
    emit(citation_event(citations))

    answer = (
        "（骨架阶段占位回答）已识别到您的提问属于金融领域，"
        "检索流程的节点编排已跑通，真实答案将在接入 Milvus 与 LLM 后生成。"
    )
    _stream_text(answer)
    return {"answer": answer, "citations": citations}


@tracked("chitchat")
def chitchat(state: RetrievalState) -> RetrievalState:
    """非金融问题走闲聊，每次回复都必须带金融检索助手提醒。"""
    logger.info("待实现：调用 LLM %s 闲聊", settings.llm.model or "<未配置>")
    logger.info("待实现：system prompt 强制开头提醒「我只是一个金融检索助手」")

    answer = (
        "我只是一个金融检索助手，以下内容可能不准确。"
        "您的提问与银行、证券、保险无关，我可以和您简单聊聊。"
    )
    _stream_text(answer)
    return {"answer": answer, "citations": []}


@tracked("not_found")
def not_found(state: RetrievalState) -> RetrievalState:
    """断崖过滤后没有任何文档，直接告知用户，不调生成 LLM。"""
    logger.info("待实现：断崖过滤后无文档，直接回复未找到")

    answer = "知识库中未找到与您问题相关的内容。"
    _stream_text(answer)
    return {"answer": answer, "citations": []}


@tracked("save_session")
def save_session(state: RetrievalState) -> RetrievalState:
    """把本轮问答写回 MongoDB。"""
    logger.info("待实现：写入会话 %s 的用户提问与助手回答", state["session_id"])
    logger.info("待实现：保存 citations 与检索中间结果，供前端回看")
    return {}


# --------------------------------------------------------------------------- 条件边
def route_after_filter(state: RetrievalState) -> str:
    return "build_prompt" if state.get("filtered_docs") else "not_found"


def _build_citations(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """骨架阶段原样透传占位文档；真实实现从 filtered_docs 提取来源信息。"""
    return [
        {
            "chunk_id": doc.get("chunk_id"),
            "title": doc.get("title", ""),
            "source": doc.get("source", "local"),
            "url": doc.get("url"),
            "score": doc.get("score", 0.0),
        }
        for doc in docs
    ]
