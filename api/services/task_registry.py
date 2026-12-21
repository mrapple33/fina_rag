"""导入任务注册表与后台执行器。

骨架阶段：任务状态与事件都放在进程内存里，SSE 端点轮询事件列表。
单进程、无 TTL，接入真实部署时需要换成 Redis 之类的共享存储。
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from api.core.logging import get_logger
from api.core.progress import reset_emitter, set_emitter
from api.core.sse import SSEEvent, done_event, error_event
from api.graphs.ingest.graph import ingest_graph
from api.graphs.ingest.nodes import discard_artifacts
from api.graphs.ingest.state import IngestState
from api.services.vector_store import FinalizeError

logger = get_logger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class Task:
    task_id: str
    file_name: str
    created_at: str
    status: str = "running"
    events: list[SSEEvent] = field(default_factory=list)
    finished: bool = False
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)


class TaskRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}

    def create(self, file_name: str) -> Task:
        task = Task(
            task_id=f"t-{uuid.uuid4().hex}",
            file_name=file_name,
            created_at=_now(),
        )
        self._tasks[task.task_id] = task
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def list(self) -> list[Task]:
        return sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)

    def push(self, task: Task, event: SSEEvent) -> None:
        task.events.append(event)


registry = TaskRegistry()

_queue: asyncio.Queue[tuple[Task, IngestState]] = asyncio.Queue()
_worker: asyncio.Task[None] | None = None
_worker_loop: asyncio.AbstractEventLoop | None = None


def _execute(task: Task, state: IngestState) -> None:
    """在线程里跑完整个导入流程，包括终止事件与 finished 置位。

    收尾必须放在线程里：外层协程随时可能被取消，如果状态与终止事件依赖
    await 之后的语句，任务就会卡在 running 且前端收不到结束信号。
    线程不受协程取消影响，finished 也在终止事件之后才置位，
    SSE 端点「已结束且已排空」的判断才成立。
    """

    def emit(event: SSEEvent) -> None:
        registry.push(task, event)

    token = set_emitter(emit)
    state["image_keys"] = []
    try:
        result = ingest_graph.invoke(state)
        task.result = {k: result[k] for k in ("stored_count", "doc_id", "domain") if k in result}
        if result.get("error"):
            task.status = "failed"
            task.error = result["error"]
            registry.push(task, error_event(result["error"]))
        elif result.get("stored_count", 0) > 0:
            task.status = "completed"
            registry.push(task, done_event(stored_count=result.get("stored_count", 0)))
        else:
            raise ValueError("没有文本块成功入库")
    except Exception as exc:
        logger.exception("导入任务 %s 失败", task.task_id)
        if not isinstance(exc, FinalizeError):
            try:
                discard_artifacts(state)
            except Exception:
                logger.exception("导入任务 %s 残留文件或图片清理失败", task.task_id)
        task.status = "failed"
        task.error = (
            str(exc) if isinstance(exc, (ValueError, FinalizeError)) else "导入失败，请查看服务日志"
        )
        registry.push(task, error_event(task.error))
    finally:
        reset_emitter(token)
        task.finished = True
        _cleanup_temp(state.get("temp_path"))


async def run_ingest_task(task: Task, state: IngestState) -> None:
    """把导入流程放到线程里执行，避免阻塞事件循环。"""
    await asyncio.to_thread(_execute, task, state)


def _cleanup_temp(temp_path: str | None) -> None:
    """清理路由层落的上传临时文件。"""
    if not temp_path:
        return
    Path(temp_path).unlink(missing_ok=True)


async def _consume_queue() -> None:
    while True:
        task, state = await _queue.get()
        try:
            await run_ingest_task(task, state)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("导入执行器处理任务 %s 时出现未预期异常", task.task_id)
        finally:
            _queue.task_done()


def _ensure_worker() -> None:
    """确保当前事件循环上有执行器在跑。

    不能在请求处理函数里直接 asyncio.create_task 跑导入：那是请求作用域的任务，
    响应结束后可能被取消，导致终止事件丢失、任务卡在 running。
    """
    global _worker, _worker_loop

    loop = asyncio.get_running_loop()
    if _worker is not None and not _worker.done() and _worker_loop is loop:
        return
    _worker_loop = loop
    _worker = loop.create_task(_consume_queue())


def enqueue(task: Task, state: IngestState) -> None:
    """把导入任务交给常驻执行器。"""
    _ensure_worker()
    _queue.put_nowait((task, state))
