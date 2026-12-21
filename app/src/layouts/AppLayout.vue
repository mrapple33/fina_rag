<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { Permission, PERMISSION_LABELS, type PermissionCode } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const navItems = computed(() => {
  const items: { name: string; path: string; label: string }[] = []
  if (auth.has(Permission.RETRIEVE)) items.push({ name: 'chat', path: '/chat', label: '检索' })
  if (auth.has(Permission.IMPORT)) items.push({ name: 'import', path: '/import', label: '导入' })
  return items
})

const permissionTags = computed(() =>
  auth.permissions.map((code) => ({
    code,
    label: PERMISSION_LABELS[code as PermissionCode] ?? code,
  })),
)

function handleLogout(): void {
  auth.logout()
  ElMessage.success('已退出登录')
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="layout">
    <header class="header">
      <div class="brand">
        <span class="brand-mark">◆</span>
        <span class="brand-name">fina-rag</span>
        <span class="brand-sub">金融检索助手</span>
      </div>

      <nav class="nav">
        <router-link
          v-for="item in navItems"
          :key="item.name"
          :to="item.path"
          class="nav-item"
          :class="{ active: route.name === item.name }"
        >
          {{ item.label }}
        </router-link>
      </nav>

      <div class="user">
        <el-tag v-for="tag in permissionTags" :key="tag.code" size="small" effect="plain">
          {{ tag.label }}
        </el-tag>
        <span class="username">{{ auth.user?.username }}</span>
        <el-button link type="danger" @click="handleLogout">退出</el-button>
      </div>
    </header>

    <main class="main">
      <router-view />
    </main>
  </div>
</template>

<style scoped>
.layout {
  display: flex;
  flex-direction: column;
  height: 100%;
}

/* 顶栏只靠一条发丝线分隔，不加投影 */
.header {
  display: flex;
  align-items: center;
  gap: 28px;
  height: 52px;
  padding: 0 24px;
  background: var(--sheet);
  border-bottom: 1px solid var(--rule);
  flex-shrink: 0;
}

.brand {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.brand-mark {
  color: var(--brass);
  font-size: 11px;
  transform: translateY(-2px);
}

.brand-name {
  font-size: var(--t-md);
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--ink);
}

.brand-sub {
  padding-left: 8px;
  border-left: 1px solid var(--rule);
  font-size: var(--t-xs);
  color: var(--ink-3);
}

/* 导航用底线标记当前页，而不是填充色块 */
.nav {
  display: flex;
  align-items: stretch;
  gap: 4px;
  height: 100%;
}

.nav-item {
  position: relative;
  display: inline-flex;
  align-items: center;
  padding: 0 14px;
  font-size: var(--t-base);
  color: var(--ink-2);
  text-decoration: none;
  transition: color 0.15s;
}

.nav-item:hover {
  color: var(--ink);
}

.nav-item.active {
  color: var(--pine);
  font-weight: 600;
}

.nav-item.active::after {
  content: '';
  position: absolute;
  inset: auto 14px -1px;
  height: 2px;
  background: var(--pine);
}

.user {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.user :deep(.el-tag) {
  --el-tag-border-color: var(--rule);
  --el-tag-text-color: var(--ink-3);
  --el-tag-bg-color: transparent;

  height: 20px;
  padding: 0 6px;
  font-size: var(--t-xs);
}

.username {
  padding-left: 10px;
  border-left: 1px solid var(--rule);
  font-size: var(--t-sm);
  color: var(--ink);
}

.main {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
</style>
