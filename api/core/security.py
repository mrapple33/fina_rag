"""令牌签发与校验、当前用户解析、权限校验。

骨架阶段用标准库 hmac 实现一个简单的签名令牌，不引入额外依赖。
接入真实 PostgreSQL 后，用户数据来源从 mock_store 换成数据库即可，
这里的签发与校验逻辑不用动。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from api.core.config import settings
from api.core.permissions import Permission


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
        settings.auth.secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return _b64encode(digest)


def create_token(user_id: str, username: str, permissions: list[str]) -> str:
    payload = _b64encode(
        json.dumps(
            {"uid": user_id, "sub": username, "perms": permissions},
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

    if not hmac.compare_digest(_sign(payload), signature):
        return None

    try:
        data = json.loads(_b64decode(payload))
    except (ValueError, json.JSONDecodeError):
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
