"""从项目根执行 python -m node_checks <单个用例>。不调用图。"""

import argparse
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from api.core.config import settings as cfg
from api.core.progress import reset_emitter, set_emitter

os.environ["HF_HUB_OFFLINE"] = "1"
logging.disable(logging.CRITICAL)

ROOT = Path("node_checks")
DATA = ROOT / "data"
cases = {}
report = {}


def case(mode):
    def register(fn):
        cases[fn.__name__] = (fn, mode)
        return fn

    return register


def call(node, state):
    before = deepcopy(state)
    report.update(node=node.__name__, before=before)
    events = []
    token = set_emitter(events.append)
    try:
        delta = node(state)
    finally:
        reset_emitter(token)
        report["events"] = [asdict(e) for e in events]
        if state != before:
            report["mutated_inputs"] = [k for k in state if before.get(k) != state[k]]
    report.update(delta=delta, after=before | delta)
    assert events[0].data["status"] == "running"
    assert events[-1].data["status"] == "done", "节点返回降级结果"
    if "answer" in delta:
        assert "".join(e.data["text"] for e in events if e.event == "token") == delta["answer"]
    return delta


@contextmanager
def watch_encoder():
    """记录每一批的真实服务响应摘要，不保存向量值。"""
    import httpx

    cfg_model = cfg.bge_m3
    url = f"{cfg_model.base_url}/encode"
    post = httpx.post
    calls = report["embedding_calls"] = []

    def observe(endpoint, **kwargs):
        response = post(endpoint, **kwargs)
        if endpoint == url:
            trace = {"http": response.status_code, "batch": len(kwargs["json"]["texts"])}
            calls.append(trace)
            if response.is_success:
                trace.update(response.json()["runtime"])
        return response

    with patch.object(httpx, "post", observe):
        yield
    assert calls and len({c["pid"] for c in calls}) == 1
    assert all(c["device"] == cfg_model.device for c in calls)
    if cfg_model.fp16 and cfg_model.device != "cpu":
        assert all(c["dtype"] == "torch.float16" for c in calls)
    assert "mutated_inputs" not in report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=cases)
    name = parser.parse_args().case
    fn, mode = cases[name]
    report.update(case=name, mode=mode)
    start = time.monotonic()
    try:
        fn()
        report["status"] = "PASS"
    except Exception as exc:
        report["status"] = "BLOCKED" if isinstance(exc, Skip) else "FAIL"
        report["error"] = type(exc).__name__
        if isinstance(exc, (Skip, AssertionError)) or (
            isinstance(exc, ValueError) and re.search(r"[\u4e00-\u9fff]", str(exc))
        ):
            report["message"] = str(exc)[:180]
        elif code := getattr(exc, "code", None):
            report["code"] = str(code)[:50]
        if exc.__cause__:
            report["cause"] = type(exc.__cause__).__name__
    report["seconds"] = round(time.monotonic() - start, 3)
    output = ROOT / "results" / f"{name}.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        {
            k: v
            for k, v in report.items()
            if k not in ("before", "after", "events", "delta", "enriched", "encoded_text")
        },
        list(report.get("delta", {})),
    )
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[report["status"]]


class Skip(Exception):
    pass


@case("只读 PostgreSQL")
def postgres():
    import psycopg

    if not cfg.postgres.dsn:
        # 仅探测项目指定虚拟机的 PostgreSQL 默认端口是否接受连接，不用虚拟机凭据。
        report["pg_ready_5432"] = psycopg.pq.Ping(
            psycopg.pq.PGconn.ping(b"host=192.168.10.150 port=5432 connect_timeout=4")
        ).name
        raise Skip("POSTGRES_DSN 为空，未连接 PostgreSQL")
    with psycopg.connect(cfg.postgres.dsn, connect_timeout=5) as conn:
        conn.read_only = True
        conn.execute(
            "select id, username, password_hash, permissions, is_active from users limit 0"
        )
        report["active_admin"] = conn.execute(
            "select exists(select 1 from users where username='admin' and is_active)"
        ).fetchone()[0]
        assert report["active_admin"]


@case("只读 MinIO")
def minio():
    from urllib3 import PoolManager, Timeout

    from api.services.media import _storage

    client = _storage()
    client._http = PoolManager(timeout=Timeout(connect=4, read=6), retries=False)
    report["bucket_exists"] = client.bucket_exists(cfg.minio.bucket)
    if not report["bucket_exists"]:
        client.list_buckets()
        report["list_buckets"] = True
        raise Skip("存储桶不存在，本次不建桶")


@case("只读 Milvus")
def milvus():
    from pymilvus import MilvusClient

    from api.services.vector_store import collection_schema

    m = cfg.milvus
    client = MilvusClient(uri=m.uri, token=m.token, db_name=m.db_name, timeout=6)
    try:
        report["collection_exists"] = client.has_collection(m.collection, timeout=6)
        if not report["collection_exists"]:
            raise Skip("目标集合不存在，本次不建集合")
        desc = client.describe_collection(m.collection, timeout=6)
        fields = {f["name"]: f for f in desc["fields"]}
        report["bad_fields"] = [
            f.name
            for f in collection_schema().fields
            if fields.get(f.name, {}).get("type") != f.dtype
        ]
        assert not report["bad_fields"]
        assert int(fields["dense_vector"]["params"]["dim"]) == m.dense_dim
        report["load_state"] = str(client.get_load_state(m.collection, timeout=6)["state"])
    finally:
        client.close()


@case("只读 MongoDB，禁用业务层自动建索引")
def mongo():
    from pymongo import MongoClient

    m = cfg.mongo
    if not m.uri:
        raise Skip("MONGO_URI 为空")
    with MongoClient(m.uri, serverSelectionTimeoutMS=5000, timeoutMS=8000) as client:
        db = client[m.db]
        report["ping"] = db.command("ping")["ok"]
        for name in (m.session_collection, m.message_collection):
            db[name].find_one({"_id": "node-check-nonexistent"}, {"_id": 1})
        report["read"] = True


@case("本地模拟身份")
def auth():
    from api.core.security import create_token, decode_token

    user = decode_token(create_token("demo", "node_check", []))
    assert user and user.user_id == "demo"
    report["temporary_secret"] = cfg.auth.secret in ("", "change-me-in-production")
    assert cfg.auth.expire_minutes > 0
