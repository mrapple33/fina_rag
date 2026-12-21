"""导入任务摘要及按顺序重放的 SSE 事件。只保存页面需要的字段。"""

from dataclasses import asdict, dataclass, field
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from api.core.config import settings
from api.core.sse import SSEEvent, error_event, node_event


@dataclass(slots=True)
class Task:
    task_id: str
    file_name: str
    created_at: str
    user_id: str = ""
    status: str = "running"
    events: list[SSEEvent] = field(default_factory=list)
    finished: bool = False
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)


def _connect():
    return psycopg.connect(settings.postgres.dsn, connect_timeout=5, row_factory=dict_row)


def _restore(row: dict) -> Task:
    return Task(
        task_id=row["task_id"],
        file_name=row["file_name"],
        created_at=row["created_at"].isoformat(),
        user_id=str(row["user_id"]),
        status=row["status"],
        events=[SSEEvent(**event) for event in row.get("events", [])],
        finished=row["status"] != "running",
        error=row["error"],
        result={"stored_count": row["stored_count"]},
    )


def create(task: Task) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO ingest_tasks (task_id, user_id, file_name, created_at, status) "
            "VALUES (%s, %s, %s, %s, 'running')",
            (task.task_id, task.user_id, task.file_name, task.created_at),
        )


def _update(conn, task: Task) -> None:
    # 每次写完整快照，若某次节点写入失败，下一次可补齐中间事件。
    conn.execute(
        """UPDATE ingest_tasks
           SET events=%s, status=%s, error=%s, stored_count=%s, updated_at=now(),
               finished_at=CASE WHEN %s THEN now() END
           WHERE task_id=%s AND user_id=%s""",
        (
            Jsonb([asdict(event) for event in task.events]),
            task.status,
            task.error,
            task.result.get("stored_count", 0),
            task.status != "running",
            task.task_id,
            task.user_id,
        ),
    )


def save(task: Task) -> None:
    with _connect() as conn:
        _update(conn, task)


def find(task_id: str, user_id: str) -> Task | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM ingest_tasks WHERE task_id=%s AND user_id=%s", (task_id, user_id)
        ).fetchone()
    return _restore(row) if row else None


def recent(user_id: str, limit: int | None, offset: int) -> list[Task]:
    with _connect() as conn:
        rows = conn.execute(
            """SELECT task_id, user_id, file_name, created_at, status, stored_count, error
               FROM ingest_tasks WHERE user_id=%s ORDER BY created_at DESC, task_id DESC
               LIMIT %s OFFSET %s""",
            (user_id, limit, offset),
        ).fetchall()
    return [_restore(row) for row in rows]


def interrupt_unfinished() -> None:
    """单 worker 启动时收尾上个进程遗留的任务，避免页面无限等待。"""
    if not settings.postgres.dsn:
        return
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM ingest_tasks WHERE status='running' FOR UPDATE"
        ).fetchall()
        for row in rows:
            task = _restore(row)
            task.status = "failed"
            task.error = "服务重启导致进度中断，请核对入库结果后重试"
            if task.events:
                last = task.events[-1]
                if last.event == "node" and last.data["status"] == "running":
                    task.events.append(
                        node_event(
                            last.data["name"], last.data["label"], "failed", error=task.error
                        )
                    )
            task.events.append(error_event(task.error))
            _update(conn, task)
