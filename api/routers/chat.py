"""检索问答。

会话与聊天记录在骨架阶段放在 services/mock_store（进程内存），
接入 MongoDB 后只替换 store，路由与契约不变。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from api.core.logging import get_logger
from api.core.permissions import Permission
from api.core.progress import reset_emitter, set_emitter
from api.core.security import CurrentUserDep, require
from api.core.sse import EVENT_DONE, EVENT_ERROR, SSEEvent, done_event, error_event
from api.graphs.retrieval.graph import retrieval_graph
from api.graphs.retrieval.state import RetrievalState
from api.services.mock_store import store

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/chat",
    tags=["chat"],
    dependencies=[Depends(require(Permission.RETRIEVE))],
)

_TITLE_MAX_LEN = 24


class SessionInfo(BaseModel):
    session_id: str
    title: str
    created_at: str
    updated_at: str


class MessageInfo(BaseModel):
    id: str
    role: str
    content: str
    citations: list[dict[str, Any]]
    created_at: str


class CreateSessionRequest(BaseModel):
    title: str | None = None


class StreamRequest(BaseModel):
    session_id: str | None = None
    query: str = Field(min_length=1, max_length=2000)


@router.get("/sessions", response_model=list[SessionInfo])
def list_sessions(user: CurrentUserDep) -> list[SessionInfo]:
    return [
        SessionInfo(
            session_id=s.session_id,
            title=s.title,
            created_at=s.created_at,
            updated_at=s.updated_at,
        )
        for s in store.list_sessions(user.user_id)
    ]


@router.post("/sessions", response_model=SessionInfo, status_code=status.HTTP_201_CREATED)
def create_session(payload: CreateSessionRequest, user: CurrentUserDep) -> SessionInfo:
    record = store.create_session(user.user_id, payload.title or "新会话")
    return SessionInfo(
        session_id=record.session_id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: str, user: CurrentUserDep) -> None:
    record = store.get_session(session_id)
    if record is None or record.user_id != user.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "会话不存在")
    store.delete_session(session_id)


@router.get("/sessions/{session_id}/messages", response_model=list[MessageInfo])
def list_messages(session_id: str, user: CurrentUserDep) -> list[MessageInfo]:
    record = store.get_session(session_id)
    if record is None or record.user_id != user.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "会话不存在")
    return [MessageInfo(**m) for m in store.list_messages(session_id)]


@router.post("/stream")
async def stream(payload: StreamRequest, user: CurrentUserDep) -> EventSourceResponse:
    record = store.get_session(payload.session_id) if payload.session_id else None
    if record is None:
        record = store.create_session(user.user_id)
    elif record.user_id != user.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "会话不存在")

    session_id = record.session_id
    store.append_message(session_id, "user", payload.query)

    # 首次提问时用问题本身作为会话标题
    if record.title == "新会话":
        store.touch_session(session_id, title=payload.query[:_TITLE_MAX_LEN])
    else:
        store.touch_session(session_id)

    state: RetrievalState = {
        "session_id": session_id,
        "user_id": user.user_id,
        "query": payload.query,
    }

    return EventSourceResponse(_stream_graph(state, session_id))


def _run_graph(state: RetrievalState, session_id: str, emit) -> None:
    """在后台线程执行检索图，并把助手回答写回会话。"""
    try:
        result = retrieval_graph.invoke(state)
        store.append_message(
            session_id,
            "assistant",
            result.get("answer", ""),
            result.get("citations", []),
        )
        emit(done_event(session_id=session_id))
    except Exception as exc:
        logger.exception("检索流程失败，会话 %s", session_id)
        emit(error_event(str(exc), session_id=session_id))


async def _stream_graph(state: RetrievalState, session_id: str) -> AsyncIterator[dict[str, str]]:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[SSEEvent] = asyncio.Queue()

    def emit(event: SSEEvent) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, event)

    token = set_emitter(emit)
    runner = asyncio.create_task(asyncio.to_thread(_run_graph, state, session_id, emit))
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=0.2)
            except TimeoutError:
                if runner.done() and queue.empty():
                    return
                continue
            yield event.to_dict()
            if event.event in (EVENT_DONE, EVENT_ERROR):
                return
    finally:
        reset_emitter(token)
