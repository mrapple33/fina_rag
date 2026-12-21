"""认证与用户创建。

骨架阶段用户数据来自 services/mock_store（进程内存）。接入 PostgreSQL 后
只需替换 store 的取数与写入，路由与契约保持不变。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from api.core.permissions import ALL_PERMISSIONS, DEFAULT_NEW_USER_PERMISSIONS, Permission
from api.core.security import CurrentUserDep, create_token
from api.services.mock_store import store

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str
    # 骨架阶段专用：模拟权限勾选，传入时覆盖该用户的实际权限。
    # 接入真实用户体系后移除此字段，权限一律以数据库为准。
    permissions: list[str] | None = None


class UserInfo(BaseModel):
    user_id: str
    username: str
    permissions: list[str]


class LoginResponse(BaseModel):
    token: str
    user: UserInfo


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=64)
    authorizer_username: str
    authorizer_password: str


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest) -> LoginResponse:
    record = store.get_user(payload.username)
    if record is None or record.password != payload.password:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")

    permissions = (
        [p for p in payload.permissions if p in ALL_PERMISSIONS]
        if payload.permissions is not None
        else record.permissions
    )

    return LoginResponse(
        token=create_token(record.user_id, record.username, permissions),
        user=UserInfo(
            user_id=record.user_id,
            username=record.username,
            permissions=permissions,
        ),
    )


@router.post("/users", response_model=UserInfo, status_code=status.HTTP_201_CREATED)
def create_user(payload: CreateUserRequest) -> UserInfo:
    """创建用户。必须提供具备 user:create 权限的授权账号密码。

    授权账号密码错误与该账号缺少权限返回同样的文案，避免被用来枚举账号。
    新用户的权限固定为登录 + 检索，不含导入与创建用户。
    """
    authorizer = store.get_user(payload.authorizer_username)
    unauthorized = HTTPException(status.HTTP_403_FORBIDDEN, "授权账号无效或缺少创建用户权限")

    if authorizer is None or authorizer.password != payload.authorizer_password:
        raise unauthorized
    if Permission.USER_CREATE.value not in authorizer.permissions:
        raise unauthorized

    record = store.create_user(payload.username, payload.password)
    if record is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已存在")

    return UserInfo(
        user_id=record.user_id,
        username=record.username,
        permissions=record.permissions,
    )


@router.get("/me", response_model=UserInfo)
def me(user: CurrentUserDep) -> UserInfo:
    return UserInfo(user_id=user.user_id, username=user.username, permissions=user.permissions)


@router.get("/default-permissions", response_model=list[str])
def default_permissions() -> list[str]:
    """新建用户的默认权限，前端创建用户成功后用它回显。"""
    return list(DEFAULT_NEW_USER_PERMISSIONS)
