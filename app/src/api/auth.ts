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
  /**
   * 登录。
   *
   * permissions 是骨架阶段专用的模拟权限勾选，传入时后端会覆盖该用户的实际权限，
   * 用于验证权限门禁。接入真实用户体系后应去掉这个参数。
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
