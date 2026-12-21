/**
 * 权限码常量。与后端 api/core/permissions.py 保持一致，改名时两处都要改。
 */
export const Permission = {
  LOGIN: 'login',
  RETRIEVE: 'retrieve',
  IMPORT: 'import',
  USER_CREATE: 'user:create',
} as const

export type PermissionCode = (typeof Permission)[keyof typeof Permission]

export const PERMISSION_LABELS: Record<PermissionCode, string> = {
  [Permission.LOGIN]: '登录',
  [Permission.RETRIEVE]: '检索',
  [Permission.IMPORT]: '导入',
  [Permission.USER_CREATE]: '创建用户',
}

export const ALL_PERMISSIONS: PermissionCode[] = Object.values(Permission)
