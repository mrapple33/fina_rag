"""检索流程编排。

load_session -> classify_intent
    ├─ 不相关 -> chitchat -> save_session -> END
    └─ 相关 -> [hybrid_search | hyde_search | mcp_web_search]  三路并行
                  -> fusion -> [graph_expand] -> rerank -> cliff_filter
                        ├─ 有文档 -> build_prompt -> generate -> save_session -> END
                        └─ 无文档 -> not_found -> save_session -> END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from api.core.config import settings
from api.graphs.retrieval import nodes
from api.graphs.retrieval.state import RetrievalState

PARALLEL_SEARCH_NODES = ["hybrid_search", "hyde_search", "mcp_web_search"]


def route_by_intent(state: RetrievalState) -> list[Send] | str:
    """相关则并行扇出到三路检索，不相关则走闲聊。"""
    if not state.get("relevant"):
        return "chitchat"
    return [Send(name, state) for name in PARALLEL_SEARCH_NODES]


def build_retrieval_graph(*, persist_session: bool = True):
    """无会话模式由调用方提供 history，仅返回本轮状态，不访问会话库。"""
    graph = StateGraph(RetrievalState)

    if persist_session:
        graph.add_node("load_session", nodes.load_session)
        graph.add_node("save_session", nodes.save_session)
    graph.add_node("classify_intent", nodes.classify_intent)
    for name in PARALLEL_SEARCH_NODES:
        graph.add_node(name, getattr(nodes, name))
    graph.add_node("fusion", nodes.fusion)
    graph.add_node("graph_expand", nodes.graph_expand)
    graph.add_node("rerank", nodes.rerank)
    graph.add_node("cliff_filter", nodes.cliff_filter)
    graph.add_node("build_prompt", nodes.build_prompt)
    graph.add_node("generate", nodes.generate)
    graph.add_node("chitchat", nodes.chitchat)
    graph.add_node("not_found", nodes.not_found)
    if persist_session:
        graph.add_edge(START, "load_session")
        graph.add_edge("load_session", "classify_intent")
        graph.add_edge("save_session", END)
    else:
        graph.add_edge(START, "classify_intent")

    # 相关则并行扇出到三路检索，不相关则走闲聊
    graph.add_conditional_edges("classify_intent", route_by_intent)

    for name in PARALLEL_SEARCH_NODES:
        graph.add_edge(name, "fusion")

    graph.add_conditional_edges(
        "fusion",
        lambda s: (
            "graph_expand"
            if (settings.neo4j.enabled and settings.neo4j.expand_enabled and s["fused_docs"])
            else "rerank"
        ),
        ["graph_expand", "rerank"],
    )
    graph.add_edge("graph_expand", "rerank")
    graph.add_edge("rerank", "cliff_filter")
    graph.add_conditional_edges(
        "cliff_filter",
        nodes.route_after_filter,
        {"build_prompt": "build_prompt", "not_found": "not_found"},
    )

    graph.add_edge("build_prompt", "generate")
    for terminal in ("generate", "not_found", "chitchat"):
        graph.add_edge(terminal, "save_session" if persist_session else END)

    return graph.compile()


retrieval_graph = build_retrieval_graph()
