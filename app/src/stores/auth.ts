import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { authApi, type UserInfo } from '@/api/auth'
import { getToken, setToken } from '@/api/client'
import { Permission, type PermissionCode } from '@/constants/permissions'

const USER_KEY = 'fina_rag_user'

function loadUser(): UserInfo | null {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as UserInfo
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const user = ref<UserInfo | null>(loadUser())

  const isAuthenticated = computed(() => token.value !== null)
  const permissions = computed<string[]>(() => user.value?.permissions ?? [])

  function has(permission: PermissionCode): boolean {
    return permissions.value.includes(permission)
  }

  /** 登录后按权限决定落地页；没有任何功能权限时落到工作台。 */
  const landingPath = computed(() => {
    if (has(Permission.RETRIEVE)) return '/chat'
    if (has(Permission.IMPORT)) return '/import'
    return '/workspace'
  })

  function persist(nextToken: string, nextUser: UserInfo): void {
    token.value = nextToken
    user.value = nextUser
    setToken(nextToken)
    localStorage.setItem(USER_KEY, JSON.stringify(nextUser))
  }

  async function login(
    username: string,
    password: string,
    mockPermissions?: PermissionCode[],
  ): Promise<void> {
    const result = await authApi.login(username, password, mockPermissions)
    persist(result.token, result.user)
  }

  function logout(): void {
    token.value = null
    user.value = null
    setToken(null)
    localStorage.removeItem(USER_KEY)
  }

  return { token, user, isAuthenticated, permissions, has, landingPath, login, logout }
})
