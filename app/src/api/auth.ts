import { request } from './client'
import type { PermissionCode } from '@/constants/permissions'

export interface UserInfo {
  user_id: string
  username: string
  permissions: string[]
}

export interface LoginResponse {
  token: string
  user: UserInfo
}

export interface CreateUserPayload {
  username: string
  password: string
  authorizer_username: string
  authorizer_password: string
}

export const authApi = {
  options() {
    return request<{ mock_permissions: boolean }>('/api/auth/options')
  },

  /**
   * 登录。
   *
   * 仅开发环境内存模式允许缩减当前账号的权限。
   */
  login(username: string, password: string, permissions?: PermissionCode[]) {
    return request<LoginResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password, permissions }),
    })
  },

  createUser(payload: CreateUserPayload) {
    return request<UserInfo>('/api/auth/users', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  me() {
    return request<UserInfo>('/api/auth/me')
  },

  defaultPermissions() {
    return request<string[]>('/api/auth/default-permissions')
  },
}
