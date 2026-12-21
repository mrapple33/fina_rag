"""会话读写。从属关系以会话为准，只有完成的问答才作为一轮加入历史。"""

import uuid
from datetime import UTC, datetime
from functools import lru_cache

from pymongo import MongoClient
from pymongo.errors import ConfigurationError

from api.core.config import settings
from api.services.mock_store import MockStore, SessionRecord, store


def _now() -> str:
    return datetime.now(UTC).isoformat()


class MongoStore:
    def __init__(self, uri: str, db_name: str, session_name: str, message_name: str):
        client = MongoClient(uri, serverSelectionTimeoutMS=5000, timeoutMS=15000)
        db = client[db_name]
        self.sessions = db[session_name]
        self.messages = db[message_name]
        self.sessions.create_index([("user_id", 1), ("updated_at", -1)])
        self.messages.create_index([("session_id", 1), ("created_at", 1), ("_id", 1)])

    @staticmethod
    def _record(row: dict) -> SessionRecord:
        return SessionRecord(
            row["_id"], row["user_id"], row["title"], row["created_at"], row["updated_at"]
        )

    def list_sessions(self, user_id: str) -> list[SessionRecord]:
        rows = self.sessions.find({"user_id": user_id}).sort("updated_at", -1)
        return [self._record(row) for row in rows]

    def create_session(self, user_id: str, title: str = "新会话") -> SessionRecord:
        now = _now()
        row = {
            "_id": f"s-{uuid.uuid4().hex}",
            "user_id": user_id,
            "title": title,
            "created_at": now,
            "updated_at": now,
        }
        self.sessions.insert_one(row)
        return self._record(row)

    def owned_session(self, session_id: str, user_id: str) -> SessionRecord | None:
        row = self.sessions.find_one({"_id": session_id, "user_id": user_id})
        return self._record(row) if row else None

    def delete_owned(self, session_id: str, user_id: str) -> bool:
        deleted = self.sessions.delete_one({"_id": session_id, "user_id": user_id})
        if not deleted.deleted_count:
            return False
        self.messages.delete_many({"session_id": session_id})
        return True

    def list_messages(self, session_id: str, limit: int | None = None) -> list[dict]:
        if limit == 0:
            return []
        rows = self.messages.find({"session_id": session_id}).sort(
            [("created_at", -1), ("_id", -1)]
        )
        if limit is not None:
            rows = rows.limit(limit)
        messages = [
            {
                "id": row["_id"],
                "role": row["role"],
                "content": row["content"],
                "created_at": row["created_at"],
                "citations": row.get("citations", []),
                "trace": row.get("trace"),
            }
            for row in rows
        ]
        return messages[::-1]

    def save_turn(
        self, session_id: str, user_id: str, query: str, answer: str, citations: list, trace: dict
    ) -> None:
        record = self.owned_session(session_id, user_id)
        if not record:
            raise ValueError("会话已删除")
        turn = f"m-{uuid.uuid4().hex}"
        now = _now()
        common = {"session_id": session_id, "created_at": now}
        pair = [
            {**common, "_id": turn + "-0", "role": "user", "content": query, "citations": []},
            {
                **common,
                "_id": turn + "-1",
                "role": "assistant",
                "content": answer,
                "citations": citations,
                "trace": trace,
            },
        ]
        updates = {"updated_at": now}
        if record.title == "新会话":
            updates["title"] = query[:24]
        try:
            self.messages.insert_many(pair)
            result = self.sessions.update_one(
                {"_id": session_id, "user_id": user_id}, {"$set": updates}
            )
            if not result.matched_count:
                raise ValueError("会话已删除")
        except Exception:
            # 兼容单机 MongoDB，写入中断时只清理本轮。
            self.messages.delete_many({"_id": {"$in": [row["_id"] for row in pair]}})
            raise


@lru_cache(maxsize=1)
def _mongo(uri: str, db: str, sessions: str, messages: str) -> MongoStore:
    return MongoStore(uri, db, sessions, messages)


def chat_store() -> MongoStore | MockStore:
    cfg = settings.mongo
    if cfg.uri:
        return _mongo(cfg.uri, cfg.db, cfg.session_collection, cfg.message_collection)
    if settings.app.env == "dev":
        return store
    raise ConfigurationError("请配置 MONGO_URI")


def history(session_id: str, user_id: str) -> list[dict]:
    db = chat_store()
    if not db.owned_session(session_id, user_id):
        raise ValueError("会话不存在")
    messages = db.list_messages(session_id, settings.retrieve.history_limit)
    return [{"role": m["role"], "content": m["content"]} for m in messages]
