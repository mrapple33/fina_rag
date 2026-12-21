"""进程内 BGE-M3 编码与 Milvus 批量写入。"""

import math
from functools import lru_cache
from itertools import batched
from pathlib import Path

from pymilvus import DataType, MilvusClient

from api.core.config import settings
from api.core.logging import get_logger

logger = get_logger(__name__)


class FinalizeError(RuntimeError):
    """新版本可能已写入，保留其引用的媒体资源。"""


# Milvus 的 VARCHAR 长度按 UTF-8 字节计算，超长表格不能直接截断。
_LIMITS = {
    "doc_id": 64,
    "import_id": 64,
    "file_name": 1024,
    "domain": 32,
    "kind": 32,
    "title": 4096,
    "parent_title": 4096,
    "content": 65535,
    "source_url": 2048,
}


@lru_cache(maxsize=1)
def _model(path: str, device: str, fp16: bool):
    if not path or not Path(path).is_dir():
        raise ValueError("请将 BGE_M3_MODEL_PATH 设置为本地 BGE-M3 模型目录")
    from FlagEmbedding import BGEM3FlagModel

    return BGEM3FlagModel(path, devices=device, use_fp16=fp16, normalize_embeddings=True)


def encode(texts: list[str]):
    cfg = settings.bge_m3
    model = _model(cfg.model_path, cfg.device, cfg.fp16)
    result = model.encode(
        texts,
        batch_size=cfg.batch_size,
        max_length=8192,
        return_dense=True,
        return_sparse=True,
        return_colbert_vecs=False,
    )
    vectors = []
    for dense, sparse in zip(result["dense_vecs"], result["lexical_weights"], strict=True):
        dense = [float(value) for value in dense]
        sparse = {int(k): float(v) for k, v in sparse.items() if v}
        if (
            len(dense) != settings.milvus.dense_dim
            or not sparse
            or not all(map(math.isfinite, dense))
            or not all(map(math.isfinite, sparse.values()))
        ):
            raise ValueError("BGE-M3 向量维度不匹配、包含无效值或稀疏向量为空")
        vectors.append((dense, sparse))
    if len(vectors) != len(texts):
        raise ValueError("BGE-M3 输出数量与文本块数量不匹配")
    return vectors


def collection_schema():
    schema = MilvusClient.create_schema(auto_id=True, enable_dynamic_field=False)
    schema.add_field("chunk_id", DataType.INT64, is_primary=True, auto_id=True)
    for name, length in _LIMITS.items():
        schema.add_field(
            name, DataType.VARCHAR, max_length=length, is_partition_key=name == "domain"
        )
    schema.add_field("chunk_index", DataType.INT32)
    schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=settings.milvus.dense_dim)
    schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
    return schema


def ensure_collection(client: MilvusClient) -> None:
    cfg = settings.milvus
    name = cfg.collection
    exists = client.has_collection(collection_name=name)
    schema = collection_schema()
    if not exists:
        indexes = MilvusClient.prepare_index_params()
        indexes.add_index(
            field_name="dense_vector", index_type="AUTOINDEX", metric_type=cfg.metric_type
        )
        indexes.add_index(
            field_name="sparse_vector",
            index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP",
            params={"inverted_index_algo": "DAAT_MAXSCORE"},
        )
        indexes.add_index(field_name="doc_id", index_type="INVERTED")
        client.create_collection(collection_name=name, schema=schema, index_params=indexes)
        return

    description = client.describe_collection(collection_name=name)
    fields = {f["name"]: f for f in description["fields"]}
    for expected in schema.fields:
        found = fields.get(expected.name, {})
        params = found.get("params", {})
        valid = found.get("type") == expected.dtype
        if expected.name == "chunk_id":
            valid &= bool(found.get("is_primary") and description.get("auto_id"))
        elif expected.name == "dense_vector":
            valid &= int(params.get("dim", 0)) == cfg.dense_dim
        elif expected.name in _LIMITS:
            valid &= int(params.get("max_length", 0)) >= _LIMITS[expected.name]
            if expected.name == "domain":
                valid &= bool(found.get("is_partition_key"))
        if not valid:
            raise ValueError(f"Milvus 集合 {name} 的 {expected.name} 结构不兼容，请更换集合或迁移")
    client.load_collection(collection_name=name)


def write_chunks(
    chunks: list[dict], doc_id: str, import_id: str, file_name: str, domain: str
) -> int:
    cfg = settings.milvus
    if not chunks:
        raise ValueError("没有可写入的文本块")
    if not cfg.uri:
        raise ValueError("请配置 MILVUS_URI")
    batch_size = settings.bge_m3.batch_size
    if batch_size <= 0:
        raise ValueError("BGE_M3_BATCH_SIZE 必须大于零")
    client = MilvusClient(uri=cfg.uri, token=cfg.token, db_name=cfg.db_name, timeout=30)
    try:
        ensure_collection(client)
        metadata = {
            "doc_id": doc_id,
            "import_id": import_id,
            "file_name": file_name,
            "domain": domain,
            "source_url": "",
        }
        count = 0
        attempted = False
        # doc_id 为 SHA-256，import_id 为后端生成的任务 ID。先写新版本再清旧版本。
        try:
            for batch in batched(chunks, batch_size, strict=False):
                rows, texts = [], []
                for chunk in batch:
                    row = {**metadata, **chunk}
                    body = row.pop("vector_text")
                    for key, size in _LIMITS.items():
                        if len(row[key].encode()) > size:
                            raise ValueError(f"块 {row['chunk_index']} 的 {key} 超过 {size} 字节")
                    texts.append("\n".join(filter(None, (row["parent_title"], row["title"], body))))
                    rows.append(row)
                for row, (dense, sparse) in zip(rows, encode(texts), strict=True):
                    row.update(dense_vector=dense, sparse_vector=sparse)
                attempted = True
                result = client.insert(collection_name=cfg.collection, data=rows)
                if result["insert_count"] != len(rows):
                    raise RuntimeError("Milvus 返回的入库数量与提交数量不一致")
                count += len(rows)
        except Exception:
            if attempted:
                try:
                    client.delete(
                        collection_name=cfg.collection, filter=f'import_id == "{import_id}"'
                    )
                except Exception as exc:
                    raise FinalizeError("Milvus 回滚未确认，请核查本次导入批次") from exc
            raise
        # 清旧版本的响应超时可能发生在删除生效之后，此时不能再回滚新版本。
        try:
            client.delete(
                collection_name=cfg.collection,
                filter=f'doc_id == "{doc_id}" and import_id != "{import_id}"',
            )
        except Exception as exc:
            raise FinalizeError("新批次已写入，旧批次清理未确认，请重试导入") from exc
        return count
    finally:
        try:
            client.close()
        except Exception:
            logger.warning("关闭 Milvus 客户端失败", exc_info=True)
