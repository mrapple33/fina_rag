"""知识图谱浏览。只开放有界查询，不向浏览器暴露驱动或 Cypher。"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from api.core.config import settings
from api.core.logging import get_logger
from api.core.permissions import Permission
from api.core.security import require
from api.services import graph_store, retrieval

logger = get_logger(__name__)
router = APIRouter(
    prefix="/api/graph", tags=["graph"], dependencies=[Depends(require(Permission.RETRIEVE))]
)


def _read(fn, *args):
    if not settings.neo4j.enabled:
        raise HTTPException(503, "知识图谱尚未启用，请配置 Neo4j 后重启后端。")
    try:
        return fn(*args)
    except Exception as exc:
        logger.warning("图谱浏览失败 (%s)", type(exc).__name__)
        raise HTTPException(503, "知识图谱暂不可用，请检查 Neo4j 配置与连接。") from None


@router.get("/search")
def search(
    domain: Literal["", "banking", "securities", "insurance"] = "",
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
):
    return _read(graph_store.search, domain, q.strip(), offset)


@router.get("/neighbors")
def neighbors(key: str = Query(min_length=1, max_length=200), offset: int = Query(0, ge=0)):
    result = _read(graph_store.neighborhood, key, offset)
    if not result:
        raise HTTPException(404, "该节点已更新，请重新搜索。")
    node = result["center"]
    if node["kind"] == "Chunk":
        try:
            docs = retrieval.fetch_chunks(
                [(node["doc_id"], node["import_id"], node["position"], node["domain"])]
            )
            if node["key"] in docs:
                result["content"] = docs[node["key"]]["content"]
            else:
                result["warning"] = "此批次已无对应文本，请检查图谱是否需要回填。"
        except Exception as exc:
            logger.warning("图谱原文读取失败 (%s)", type(exc).__name__)
            result["warning"] = "暂时无法读取 Milvus 原文。"
    return result
