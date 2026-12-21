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
  padding: 24px;
}

.icon {
  font-size: 56px;
  line-height: 1;
}

.title {
  margin: 8px 0 12px;
  font-size: 20px;
  font-weight: 600;
}

.desc {
  margin: 0 0 20px;
  font-size: 14px;
  line-height: 1.8;
  color: #606266;
}
</style>
