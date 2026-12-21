<script setup lang="ts">
import { useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

function handleLogout(): void {
  auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="workspace">
    <el-empty description=" ">
      <template #image>
        <div class="icon">🔒</div>
      </template>
      <h2 class="title">您当前没有任何功能权限</h2>
      <p class="desc">
        当前账号（{{ auth.user?.username }}）只具备登录权限，无法访问检索或导入页面。
        <br />
        请联系管理员为您开通相应权限。
      </p>
      <el-button type="primary" plain @click="handleLogout">退出登录</el-button>
    </el-empty>
  </div>
</template>

<style scoped>
.workspace {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 32px 24px;
}

/* 模板里的 emoji 隐去，用一道黄铜短线代替 */
.icon {
  display: none;
}

.workspace :deep(.el-empty__description) {
  margin-top: 0;
}

.workspace :deep(.el-empty__image) {
  width: 26px;
  height: 2px;
  margin: 0 auto 22px;
  background: var(--brass);
}

.title {
  margin: 0 0 12px;
  font-size: var(--t-xl);
  font-weight: 600;
  color: var(--ink);
}

.desc {
  max-width: 30rem;
  margin: 0 auto 24px;
  font-size: var(--t-base);
  line-height: 1.85;
  color: var(--ink-2);
}
</style>
