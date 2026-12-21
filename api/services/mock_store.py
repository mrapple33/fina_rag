"""骨架阶段的内存数据存储。

用户、会话、聊天记录都放在进程内存里，进程重启即清空。
接入真实 PostgreSQL / MongoDB 时，替换这一层即可，路由层不用改。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from api.core.permissions import ALL_PERMISSIONS, DEFAULT_NEW_USER_PERMISSIONS


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class UserRecord:
    user_id: str
    username: str
    password: str
    permissions: list[str] = field(default_factory=list)


@dataclass(slots=True)
class SessionRecord:
    session_id: str
    user_id: str
    title: str
    created_at: str
    updated_at: str


class MockStore:
    def __init__(self) -> None:
        self._users: dict[str, UserRecord] = {}
        self._sessions: dict[str, SessionRecord] = {}
        self._messages: dict[str, list[dict[str, Any]]] = {}
        self._seed()

    def _seed(self) -> None:
        self._users["admin"] = UserRecord(
            user_id="u-admin",
            username="admin",
            password="admin123",
            permissions=list(ALL_PERMISSIONS),
        )

    # ------------------------------------------------------------------ 用户
    def get_user(self, username: str) -> UserRecord | None:
        return self._users.get(username)

    def create_user(self, username: str, password: str) -> UserRecord | None:
        if username in self._users:
            return None
        record = UserRecord(
            user_id=f"u-{uuid.uuid4().hex[:12]}",
            username=username,
            password=password,
            permissions=list(DEFAULT_NEW_USER_PERMISSIONS),
        )
        self._users[username] = record
        return record

    def list_users(self) -> list[UserRecord]:
        return list(self._users.values())

    # ------------------------------------------------------------------ 会话
    def list_sessions(self, user_id: str) -> list[SessionRecord]:
        items = [s for s in self._sessions.values() if s.user_id == user_id]
        return sorted(items, key=lambda s: s.updated_at, reverse=True)

    def create_session(self, user_id: str, title: str = "新会话") -> SessionRecord:
        record = SessionRecord(
            session_id=f"s-{uuid.uuid4().hex[:12]}",
            user_id=user_id,
            title=title,
            created_at=_now(),
            updated_at=_now(),
        )
        self._sessions[record.session_id] = record
        self._messages[record.session_id] = []
        return record

    def get_session(self, session_id: str) -> SessionRecord | None:
        return self._sessions.get(session_id)

    def owned_session(self, session_id: str, user_id: str) -> SessionRecord | None:
        record = self.get_session(session_id)
        return record if record and record.user_id == user_id else None

    def delete_owned(self, session_id: str, user_id: str) -> bool:
        return bool(self.owned_session(session_id, user_id) and self.delete_session(session_id))

    def delete_session(self, session_id: str) -> bool:
        if session_id not in self._sessions:
            return False
        del self._sessions[session_id]
        self._messages.pop(session_id, None)
        return True

    def touch_session(self, session_id: str, title: str | None = None) -> None:
        record = self._sessions.get(session_id)
        if record is None:
            return
        record.updated_at = _now()
        if title:
            record.title = title

    # ------------------------------------------------------------------ 消息
    def list_messages(self, session_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        rows = self._messages.get(session_id, [])
        if limit == 0:
            return []
        return list(rows if limit is None else rows[-limit:])

    def save_turn(
        self, session_id: str, user_id: str, query: str, answer: str, citations: list, trace: dict
    ) -> None:
        record = self.owned_session(session_id, user_id)
        if not record:
            raise ValueError("会话已删除")
        self.append_message(session_id, "user", query)
        message = self.append_message(session_id, "assistant", answer, citations)
        message["trace"] = trace
        self.touch_session(session_id, title=query[:24] if record.title == "新会话" else None)

    def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        citations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        message = {
            "id": f"m-{uuid.uuid4().hex[:12]}",
            "role": role,
            "content": content,
            "citations": citations or [],
            "created_at": _now(),
        }
        self._messages.setdefault(session_id, []).append(message)
        return message


store = MockStore()
