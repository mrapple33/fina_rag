"""单数据库、参数化 Cypher。仅写入应用自己的 FinaKG 节点。"""

from itertools import batched
from threading import Lock

from neo4j import READ_ACCESS, GraphDatabase, Query

from api.core.config import settings
from api.services.graph_structure import DOMAINS, Structure

_driver = None
_initialized = False
_lock = Lock()


def driver():
    global _driver
    cfg = settings.neo4j
    if not (cfg.enabled and cfg.uri and cfg.username and cfg.password and cfg.database):
        raise ValueError("Neo4j 未启用或连接配置不完整")
    with _lock:
        if _driver is None:
            _driver = GraphDatabase.driver(
                cfg.uri,
                auth=(cfg.username, cfg.password),
                connection_timeout=cfg.timeout_seconds,
                connection_acquisition_timeout=cfg.timeout_seconds,
                max_transaction_retry_time=0,
            )
    return _driver


def close():
    global _driver, _initialized
    with _lock:
        if _driver is not None:
            _driver.close()
        _driver = None
        _initialized = False


def read(query: str, **params):
    cfg = settings.neo4j
    with driver().session(database=cfg.database, default_access_mode=READ_ACCESS) as session:
        return session.run(Query(query, timeout=cfg.timeout_seconds), params).data()


def _prepare(session):
    global _initialized
    with _lock:
        if _initialized:
            return
        for statement in (
            "CREATE CONSTRAINT fina_kg_key IF NOT EXISTS FOR (n:FinaKG) REQUIRE n.key IS UNIQUE",
            "CREATE INDEX fina_kg_doc IF NOT EXISTS FOR (n:FinaKG) ON (n.doc_id)",
        ):
            session.run(Query(statement, timeout=30)).consume()
        _initialized = True


def _replace(tx, structure):
    doc = structure.document
    # 使用同一事务替换该文件的旧结构。其他文档及共享领域节点不删除。
    tx.run(
        """
        MERGE (d:FinaKG:Document {key:$doc.key}) SET d += $doc
        WITH d OPTIONAL MATCH (:FinaKG:Domain)-[r:CONTAINS]->(d) DELETE r
        """,
        doc=doc,
    ).consume()
    tx.run(
        """
        MATCH (n:FinaKG {doc_id:$id})
        WHERE n.kind IN ['Chapter','Article','Chunk']
        DETACH DELETE n
        """,
        id=doc["doc_id"],
    ).consume()
    tx.run(
        """
        MERGE (n:FinaKG:Domain {key:$key})
        SET n.kind='Domain', n.domain=$domain, n.title=$title, n.position=0
        """,
        key="domain:" + doc["domain"],
        domain=doc["domain"],
        title=DOMAINS[doc["domain"]],
    ).consume()
    for kind in ("Chapter", "Article", "Chunk"):
        for rows in batched((n for n in structure.nodes if n["kind"] == kind), 500, strict=False):
            tx.run(
                f"UNWIND $rows AS row CREATE (n:FinaKG:{kind}) SET n = row", rows=list(rows)
            ).consume()
    for rel in ("CONTAINS", "NEXT", "REFERENCES", "HAS_CHUNK"):
        for rows in batched((e for e in structure.edges if e["rel"] == rel), 500, strict=False):
            result = tx.run(
                f"""
                UNWIND $rows AS row
                MATCH (a:FinaKG {{key:row.start}})
                MATCH (b:FinaKG {{key:row.end}})
                CREATE (a)-[:{rel}]->(b)
                RETURN count(*) AS created
                """,
                rows=list(rows),
            ).single()
            if result["created"] != len(rows):
                raise ValueError("图谱关系缺少端点")


def replace(structure: Structure):
    with driver().session(database=settings.neo4j.database) as session:
        _prepare(session)
        with session.begin_transaction(timeout=max(30, settings.neo4j.timeout_seconds)) as tx:
            _replace(tx, structure)
            tx.commit()


def search(domain: str, query: str, offset: int):
    rows = read(
        """
        MATCH (n:FinaKG)
        WHERE ($domain='' OR n.domain=$domain)
          AND (($q='' AND n:Document) OR
               ($q<>'' AND NOT n:Chunk AND toLower(n.title) CONTAINS toLower($q)))
        RETURN properties(n) AS node
        ORDER BY n.title=$q DESC, n.file_name, n.position, n.key
        SKIP $offset LIMIT 21
        """,
        domain=domain,
        q=query,
        offset=offset,
    )
    return {"items": [r["node"] for r in rows[:20]], "more": len(rows) > 20}


def neighborhood(key: str, offset: int):
    rows = read(
        """
        MATCH (c:FinaKG {key:$key})
        OPTIONAL MATCH (c)-[r:CONTAINS|HAS_CHUNK|NEXT|REFERENCES]-(n:FinaKG)
        WITH c,n,r, startNode(r)=c AS outgoing
        ORDER BY CASE type(r) WHEN 'REFERENCES' THEN 0 WHEN 'NEXT' THEN 1
                 WHEN 'HAS_CHUNK' THEN 2 ELSE 3 END, n.position,n.key,outgoing
        RETURN properties(c) AS center, properties(n) AS node, type(r) AS rel, outgoing
        SKIP $offset LIMIT 9
        """,
        key=key,
        offset=offset,
    )
    if not rows:
        return None
    return {
        "center": rows[0]["center"],
        "more": len(rows) > 8,
        "neighbors": [
            {k: v for k, v in row.items() if k != "center"} for row in rows[:8] if row["node"]
        ],
    }


def related(seeds: list[dict], limit: int, excluded: list[str]):
    # 限定同一导入批次，优先明确引用，其次同一条的其他块和相邻条文。
    return read(
        """
        UNWIND $seeds AS seed
        MATCH (src:FinaKG:Chunk {key:seed.key})<-[:HAS_CHUNK]-(a:FinaKG:Article)
        MATCH path=(a)-[:REFERENCES|NEXT*0..1]-(b:FinaKG:Article)
        MATCH (b)-[:HAS_CHUNK]->(dst:FinaKG:Chunk)
        WHERE dst.import_id=src.import_id AND dst.doc_id=src.doc_id
          AND dst.domain=src.domain AND NOT dst.key IN $excluded
        WITH seed, a, b, dst, head(relationships(path)) AS edge
        WITH seed,a,b,dst,CASE WHEN edge IS NULL THEN 'SAME_ARTICLE'
            WHEN type(edge)='NEXT' THEN 'NEXT'
            WHEN startNode(edge)=a THEN 'REFERENCES' ELSE 'REFERENCED_BY' END AS relation
        WITH seed,a,b,dst,relation,CASE relation WHEN 'REFERENCES' THEN 0
            WHEN 'SAME_ARTICLE' THEN 1 WHEN 'REFERENCED_BY' THEN 2 ELSE 3 END AS priority
        ORDER BY priority,seed.rank,abs(seed.position-dst.position),
                 dst.position,a.position,b.position
        WITH dst,head(collect({seed:seed.key, from_title:a.title, to_title:b.title,
             relation:relation, priority:priority, rank:seed.rank,
             distance:abs(seed.position-dst.position)})) AS path
        RETURN dst.key AS key, dst.position AS position, path
        ORDER BY path.priority,path.rank,path.distance,dst.position,dst.key LIMIT $limit
        """,
        seeds=seeds,
        excluded=excluded,
        limit=limit,
    )
