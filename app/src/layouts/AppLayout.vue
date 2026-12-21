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

.header {
  display: flex;
  align-items: center;
  gap: 24px;
  height: 56px;
  padding: 0 24px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  flex-shrink: 0;
}

.brand {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.brand-mark {
  color: #409eff;
  font-size: 16px;
}

.brand-name {
  font-size: 17px;
  font-weight: 600;
}

.brand-sub {
  font-size: 12px;
  color: #909399;
}

.nav {
  display: flex;
  gap: 4px;
  margin-left: 16px;
}

.nav-item {
  padding: 6px 14px;
  border-radius: 6px;
  font-size: 14px;
  color: #606266;
  text-decoration: none;
  transition: background 0.15s;
}

.nav-item:hover {
  background: #f0f2f5;
}

.nav-item.active {
  background: #ecf5ff;
  color: #409eff;
  font-weight: 500;
}

.user {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.username {
  font-size: 14px;
  color: #303133;
  margin-left: 4px;
}

.main {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
</style>
