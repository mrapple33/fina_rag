"""权限码常量。

前后端各维护一份同名清单（前端见 app/src/constants/permissions.ts），
改名时两处都要改。
"""

from __future__ import annotations

from enum import StrEnum


class Permission(StrEnum):
    LOGIN = "login"
    RETRIEVE = "retrieve"
    IMPORT = "import"
    USER_CREATE = "user:create"


# 权限码 -> 前端展示名
PERMISSION_LABELS: dict[str, str] = {
    Permission.LOGIN: "登录",
    Permission.RETRIEVE: "检索",
    Permission.IMPORT: "导入",
    Permission.USER_CREATE: "创建用户",
}

ALL_PERMISSIONS: list[str] = [p.value for p in Permission]

# 新建用户的默认权限：可登录、可检索，无导入、无创建用户
DEFAULT_NEW_USER_PERMISSIONS: list[str] = [
    Permission.LOGIN.value,
    Permission.RETRIEVE.value,
]
