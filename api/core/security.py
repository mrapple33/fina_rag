"""令牌签发、有效期校验与权限依赖。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from api.core.config import settings
from api.core.permissions import Permission

# 开发环境未配置时按进程生成临时密钥，避免使用公开的示例值签发令牌。
_TEMP_SECRET = secrets.token_bytes(32)


@dataclass(slots=True)
class CurrentUser:
    user_id: str
    username: str
    permissions: list[str] = field(default_factory=list)

    def has(self, permission: Permission | str) -> bool:
        code = permission.value if isinstance(permission, Permission) else permission
        return code in self.permissions


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(payload: str) -> str:
    digest = hmac.new(
        _TEMP_SECRET
        if settings.auth.secret in ("", "change-me-in-production")
        else settings.auth.secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return _b64encode(digest)


def create_token(user_id: str, username: str, permissions: list[str]) -> str:
    payload = _b64encode(
        json.dumps(
            {
                "uid": user_id,
                "sub": username,
                "perms": permissions,
                "exp": int(time.time()) + settings.auth.expire_minutes * 60,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    )
    return f"{payload}.{_sign(payload)}"


def decode_token(token: str) -> CurrentUser | None:
    try:
        payload, signature = token.split(".", 1)
    except ValueError:
        return None

    if not signature.isascii() or not hmac.compare_digest(_sign(payload), signature):
        return None

    try:
        data = json.loads(_b64decode(payload))
    except ValueError, json.JSONDecodeError:
        return None

    if data.get("exp", 0) <= time.time():
        return None
    return CurrentUser(
        user_id=data.get("uid", ""),
        username=data.get("sub", ""),
        permissions=data.get("perms", []),
    )


def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "缺少访问令牌")

    user = decode_token(authorization[7:].strip())
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "访问令牌无效")

    return user


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


def require(permission: Permission):
    """生成一个校验指定权限的依赖。"""

    def dependency(user: CurrentUserDep) -> CurrentUser:
        if not user.has(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"缺少权限：{permission.value}")
        return user

    return dependency
