"""独立测试任务历史，不上传文件、不启动导入图。"""

from contextlib import nullcontext

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from api.core.config import settings
from api.core.security import CurrentUser, get_current_user
from api.core.sse import done_event, node_event
from api.main import app
from api.routers import ingest
from api.services import ingest_history
from api.services.task_registry import TaskRegistry


def finish(registry, task):
    registry.push(task, node_event("chunk", "文档切块", "running"))
    registry.push(task, node_event("chunk", "文档切块", "done", elapsed=0.123))
    task.status = "completed"
    task.result = {"stored_count": 8}
    registry.push(task, done_event(stored_count=8))
    task.finished = True


def test_replay_and_user_scope(monkeypatch):
    monkeypatch.setattr(settings.postgres, "dsn", "")
    tasks = TaskRegistry()
    monkeypatch.setattr(ingest, "registry", tasks)
    task = tasks.create("示例.pdf", "1")
    finish(tasks, task)
    second = tasks.create("产品.md", "1")
    user = CurrentUser("1", "demo", ["import"])
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    path = "/api/ingest/tasks"
    detail = f"{path}/{task.task_id}"
    with TestClient(app) as client:
        assert client.get(path + "?limit=1").json()[0]["task_id"] == second.task_id
        assert client.get(path + "?offset=1").json()[0]["stored_count"] == 8
        events = client.get(detail + "/events").text
        assert events.count("event: node") == 2 and events.count("event: done") == 1
        assert "0.123" in events
        user.user_id = "2"
        assert client.get(path).json() == []
        assert client.get(detail).status_code == client.get(detail + "/events").status_code == 404


def test_pg_snapshots_and_recovery(monkeypatch):
    """连接真实 PG，仅在当前连接的临时表测试，强制回滚。"""
    if not settings.postgres.dsn:
        pytest.skip("未配置 PostgreSQL")
    with psycopg.connect(settings.postgres.dsn, connect_timeout=5, row_factory=dict_row) as db:
        with db.transaction(force_rollback=True):
            db.execute("CREATE TEMP TABLE ingest_tasks (LIKE public.ingest_tasks INCLUDING ALL)")
            assert db.execute(
                "SELECT to_regclass('ingest_tasks') <> to_regclass('public.ingest_tasks') AS safe"
            ).fetchone()["safe"]
            monkeypatch.setattr(ingest_history, "_connect", lambda: nullcontext(db))
            tasks = TaskRegistry()
            task = tasks.create("模拟.pdf", "1")
            finish(tasks, task)
            active = tasks.create("中断.md", "1")
            tasks.push(active, node_event("chunk", "文档切块", "running"))
            assert ingest_history.find(active.task_id, "1").events == active.events
            restored = TaskRegistry()
            assert restored.list("2") == []
            assert restored.get(task.task_id, "2") is None
            previous = restored.get(task.task_id, "1")
            assert previous.finished and previous.result["stored_count"] == 8
            assert previous.events == task.events and previous.file_name == "模拟.pdf"
            failed = restored.get(active.task_id, "1")
            assert failed.status == "failed" and failed.finished
            assert failed.events[-2].data["status"] == "failed"
            assert failed.events[-1].event == "error"
            assert len(restored.list("1", 1, 1)) == 1
            assert all(not t.events for t in restored.list("1"))

            user = CurrentUser("1", "demo", ["import"])
            monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
            monkeypatch.setattr(ingest, "registry", restored)
            with TestClient(app) as client:
                replay = client.get(f"/api/ingest/tasks/{task.task_id}/events")
                assert replay.status_code == 200 and "0.123" in replay.text
                assert replay.text.count("event: done") == 1
                interrupted = client.get(f"/api/ingest/tasks/{active.task_id}/events")
                assert "event: error" in interrupted.text and "服务重启" in interrupted.text

            retry = restored.create("进度补写.md", "1")
            with monkeypatch.context() as patch:

                def unavailable(_task):
                    raise psycopg.OperationalError("模拟中断")

                patch.setattr(ingest_history, "save", unavailable)
                finish(restored, retry)
                assert retry.status == "completed"
            restored.list("1")
            saved = ingest_history.find(retry.task_id, "1")
            assert saved.finished and saved.events == retry.events
