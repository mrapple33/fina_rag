"""检索流程状态定义。"""

from __future__ import annotations

from typing import Any, TypedDict


class RetrievalState(TypedDict, total=False):
    session_id: str
    user_id: str
    query: str

    # 会话历史：[{role, content}]
    history: list[dict[str, Any]]

    # 意图识别结果
    relevant: bool
    domains: list[str]
    rewritten_query: str

    # 三路检索结果
    hybrid_docs: list[dict[str, Any]]
    hyde_docs: list[dict[str, Any]]
    web_docs: list[dict[str, Any]]
    # 各路失败原因。三路并行执行，若共用一个字典键会触发并发写入冲突，故拆成三个字段。
    hybrid_error: str
    hyde_error: str
    web_error: str

    # RRF 融合后的两路向量结果
    fused_docs: list[dict[str, Any]]
    graph_docs: list[dict[str, Any]]
    graph_error: str
    # 送入 rerank 的完整候选集（融合结果 + web 结果）
    candidates: list[dict[str, Any]]

    # 重排与断崖过滤
    reranked_docs: list[dict[str, Any]]
    filtered_docs: list[dict[str, Any]]

    # 生成
    context: str
    # 按引用顺序、完成预算裁切后的实际生成输入。
    context_sections: list[str]
    answer: str
    citations: list[dict[str, Any]]
    trace: dict[str, Any]
    error: str
