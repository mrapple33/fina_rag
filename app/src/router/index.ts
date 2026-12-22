import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { Permission, type PermissionCode } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true },
  },
  {
    path: '/',
    component: () => import('@/layouts/AppLayout.vue'),
    children: [
      {
        path: '',
        name: 'root',
        component: () => import('@/views/WorkspaceView.vue'),
      },
      {
        path: 'chat',
        name: 'chat',
        component: () => import('@/views/ChatView.vue'),
        meta: { permission: Permission.RETRIEVE },
      },
      {
        path: 'graph',
        name: 'graph',
        component: () => import('@/views/GraphView.vue'),
        meta: { permission: Permission.RETRIEVE },
      },
      {
        path: 'import',
        name: 'import',
        component: () => import('@/views/ImportView.vue'),
        meta: { permission: Permission.IMPORT },
      },
      {
        path: 'workspace',
        name: 'workspace',
        component: () => import('@/views/WorkspaceView.vue'),
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/',
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const auth = useAuthStore()

  if (to.meta.public) {
    return auth.isAuthenticated && to.name === 'login' ? auth.landingPath : true
  }

  if (!auth.isAuthenticated) {
    return { name: 'login' }
  }

  // 根路径按权限分流到第一个可用的页面
  if (to.name === 'root') {
    return auth.landingPath
  }

  const required = to.meta.permission as PermissionCode | undefined
  if (required && !auth.has(required)) {
    return { name: 'workspace' }
  }

  return true
})

export default router
