"""导入流程编排。

save_file -> convert_mineru -> process_media -> classify_domain
                                                  ├─ 合规 ─> chunk -> embed_store -> [graph_store]
                                                  └─ 不合规 ─> cleanup -> END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from api.graphs.ingest import nodes
from api.graphs.ingest.state import IngestState


def build_ingest_graph():
    graph = StateGraph(IngestState)

    graph.add_node("save_file", nodes.save_file)
    graph.add_node("convert_mineru", nodes.convert_mineru)
    graph.add_node("process_media", nodes.process_media)
    graph.add_node("classify_domain", nodes.classify_domain)
    graph.add_node("cleanup", nodes.cleanup)
    graph.add_node("chunk", nodes.chunk)
    graph.add_node("embed_store", nodes.embed_store)
    graph.add_node("graph_store", nodes.store_graph)

    graph.add_edge(START, "save_file")
    graph.add_edge("save_file", "convert_mineru")
    graph.add_edge("convert_mineru", "process_media")
    graph.add_edge("process_media", "classify_domain")

    graph.add_conditional_edges(
        "classify_domain",
        nodes.route_by_domain,
        {"chunk": "chunk", "cleanup": "cleanup"},
    )

    graph.add_edge("chunk", "embed_store")
    graph.add_conditional_edges(
        "embed_store",
        lambda s: "graph_store" if s.get("section_links") else END,
        ["graph_store", END],
    )
    graph.add_edge("graph_store", END)
    graph.add_edge("cleanup", END)

    return graph.compile()


ingest_graph = build_ingest_graph()
