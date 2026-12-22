<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDown, ChatDotRound, FolderOpened, Share, SwitchButton } from '@element-plus/icons-vue'
import BrandMark from '@/components/BrandMark.vue'

import { Permission, PERMISSION_LABELS, type PermissionCode } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const navItems = computed(() => {
  const items: { name: string; path: string; label: string }[] = []
  if (auth.has(Permission.RETRIEVE)) items.push({ name: 'chat', path: '/chat', label: '知识问答' })
  if (auth.has(Permission.RETRIEVE))
    items.push({ name: 'graph', path: '/graph', label: '知识图谱' })
  if (auth.has(Permission.IMPORT))
    items.push({ name: 'import', path: '/import', label: '文档导入' })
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
    <header>
      <router-link class="home" to="/" aria-label="Fina 金融智库首页"><BrandMark /></router-link>
      <nav aria-label="主导航">
        <router-link
          v-for="item in navItems"
          :key="item.name"
          :to="item.path"
          :class="{ active: route.name === item.name }"
        >
          <el-icon :size="18"
            ><component
              :is="
                item.name === 'chat' ? ChatDotRound : item.name === 'graph' ? Share : FolderOpened
              "
          /></el-icon>
          {{ item.label }}
        </router-link>
      </nav>
      <el-dropdown trigger="click" placement="bottom-end" @command="handleLogout">
        <button class="user" aria-label="账号与权限">
          <span class="avatar">{{ auth.user?.username.slice(0, 1).toUpperCase() }}</span>
          <span class="username">{{ auth.user?.username }}</span>
          <el-icon><ArrowDown /></el-icon>
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <div class="account">
              <strong>{{ auth.user?.username }}</strong>
              <p>当前权限</p>
              <span v-for="tag in permissionTags" :key="tag.code">{{ tag.label }}</span>
            </div>
            <el-dropdown-item divided :icon="SwitchButton" command="logout"
              >退出登录</el-dropdown-item
            >
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </header>
    <main><router-view /></main>
  </div>
</template>

<style scoped>
.layout {
  height: 100%;
  display: flex;
  flex-direction: column;
}
header {
  background: var(--navy);
  display: flex;
  align-items: center;
  height: 68px;
  flex: none;
  padding: 0 clamp(20px, 4vw, 70px);
  gap: clamp(36px, 6vw, 112px);
}
.home {
  display: inline-flex;
  font-size: 18px;
  text-decoration: none;
}
nav {
  height: 100%;
  flex: 1;
  display: flex;
  gap: 32px;
}
nav a {
  display: flex;
  align-items: center;
  gap: 9px;
  color: #c1d0d5;
  text-decoration: none;
  font-size: 15px;
  position: relative;
  white-space: nowrap;
}
nav a:hover,
nav a.active {
  color: white;
}
nav a.active::after {
  content: '';
  position: absolute;
  inset: auto 0 0;
  height: 3px;
  background: var(--gold);
}
nav .active .el-icon {
  color: var(--gold);
}
.user {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #f0f4f4;
}
.username {
  max-width: 9em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: #284754;
  color: var(--gold);
  border: 1px solid #536b70;
  font-weight: 600;
}
.account {
  padding: 12px 18px;
  min-width: 190px;
  max-width: 280px;
  overflow-wrap: anywhere;
}
.account p {
  font-size: 12px;
  color: var(--muted);
  margin: 12px 0 4px;
}
.account span {
  color: var(--teal);
  margin-right: 10px;
  font-size: 13px;
}
main {
  min-height: 0;
  flex: 1;
  overflow: auto;
}
@media (max-width: 800px) {
  header {
    gap: 16px;
    height: 58px;
    padding: 0 16px;
  }
  .home {
    font-size: 15px;
  }
  .home :deep(.brand span),
  .username,
  nav .el-icon,
  .user .el-icon {
    display: none;
  }
  nav {
    gap: 18px;
    justify-content: center;
  }
  nav a {
    font-size: 14px;
  }
}
@media (max-width: 380px) {
  .home :deep(.brand strong) {
    display: none;
  }
  header {
    padding: 0 10px;
    gap: 8px;
  }
  nav {
    gap: 12px;
  }
  .home {
    font-size: 13px;
  }
}
</style>
