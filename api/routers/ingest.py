"""文档导入。

上传 -> 校验 -> 落临时文件 -> 后台跑导入图 -> SSE 推送节点进度。
"""

from __future__ import annotations

import asyncio
import ntpath
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from api.core.config import settings
from api.core.logging import get_logger
from api.core.permissions import Permission
from api.core.security import CurrentUserDep, require
from api.services.ingest_history import Task
from api.services.task_registry import enqueue, registry

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/ingest",
    tags=["ingest"],
    dependencies=[Depends(require(Permission.IMPORT))],
)

_CHUNK_SIZE = 1024 * 1024


class UploadResponse(BaseModel):
    task_id: str
    file_name: str


class TaskInfo(BaseModel):
    task_id: str
    file_name: str
    status: str
    created_at: str
    error: str | None = None
    stored_count: int = 0


def _to_info(task: Task) -> TaskInfo:
    return TaskInfo(
        task_id=task.task_id,
        file_name=task.file_name,
        status=task.status,
        created_at=task.created_at,
        error=task.error,
        stored_count=task.result.get("stored_count", 0),
    )


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload(file: Annotated[UploadFile, File()], user: CurrentUserDep) -> UploadResponse:
    file_name = Path((file.filename or "").replace("\\", "/")).name
    if not file_name or ":" in file_name or "\x00" in file_name or ntpath.isreserved(file_name):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "文件名为空或非法")

    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext not in settings.storage.allowed_extensions:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"不支持的文件类型：.{ext}，仅支持 {', '.join(settings.storage.allowed_extensions)}",
        )

    max_bytes = settings.storage.max_size_mb * 1024 * 1024
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}")
    try:
        with tmp:
            size = 0
            while chunk := await file.read(_CHUNK_SIZE):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        f"文件超过上限 {settings.storage.max_size_mb} MB",
                    )
                tmp.write(chunk)
            if not size:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "文件内容为空")
        task = await asyncio.to_thread(registry.create, file_name, user.user_id)
        enqueue(
            task,
            {
                "task_id": task.task_id,
                "file_name": file_name,
                "file_ext": ext,
                "temp_path": tmp.name,
            },
        )
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise

    logger.info("已接收上传 %s，任务 %s", file_name, task.task_id)
    return UploadResponse(task_id=task.task_id, file_name=file_name)


@router.get("/tasks", response_model=list[TaskInfo])
def list_tasks(
    user: CurrentUserDep,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TaskInfo]:
    return [_to_info(t) for t in registry.list(user.user_id, limit, offset)]


@router.get("/tasks/{task_id}", response_model=TaskInfo)
def get_task(task_id: str, user: CurrentUserDep) -> TaskInfo:
    task = registry.get(task_id, user.user_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    return _to_info(task)


@router.get("/tasks/{task_id}/events")
async def task_events(task_id: str, user: CurrentUserDep) -> EventSourceResponse:
    task = await asyncio.to_thread(registry.get, task_id, user.user_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")

    async def stream() -> AsyncIterator[dict[str, str]]:
        index = 0
        while True:
            while index < len(task.events):
                yield task.events[index].to_dict()
                index += 1
            # 必须同时满足「已结束」和「已排空」才能收尾：
            # 最后一次事件追加与 finished 置位可能紧挨着发生，
            # 只看 finished 会把那个事件漏掉。
            if task.finished and index >= len(task.events):
                return
            await asyncio.sleep(0.05)

    return EventSourceResponse(stream())
