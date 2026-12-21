"""认证账户。配置 POSTGRES_DSN 后使用 PostgreSQL，不在连接失败时回退到模拟用户。"""

from dataclasses import dataclass

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from api.core.config import settings
from api.services.mock_store import store

_hasher = PasswordHasher()


@dataclass
class Account:
    user_id: str
    username: str
    permissions: list[str]


def _connect():
    return psycopg.connect(settings.postgres.dsn, connect_timeout=5)


def authenticate(username: str, password: str) -> Account | None:
    if not settings.postgres.dsn:
        record = store.get_user(username)
        if settings.app.env != "dev" or not record or record.password != password:
            return None
        return Account(record.user_id, username, record.permissions)

    with _connect() as conn:
        row = conn.execute(
            "SELECT id, password_hash, permissions FROM users WHERE username=%s AND is_active",
            (username,),
        ).fetchone()
    if row is None:
        return None
    try:
        _hasher.verify(row[1], password)
    except InvalidHashError, VerificationError:
        return None
    return Account(str(row[0]), username, row[2])


def register(username: str, password: str) -> Account | None:
    if not settings.postgres.dsn:
        record = store.create_user(username, password)
        return Account(record.user_id, username, record.permissions) if record else None

    with _connect() as conn:
        row = conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) "
            "ON CONFLICT (username) DO NOTHING RETURNING id, permissions",
            (username, _hasher.hash(password)),
        ).fetchone()
    return Account(str(row[0]), username, row[1]) if row else None
