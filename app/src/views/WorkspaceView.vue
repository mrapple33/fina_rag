<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Lock } from '@element-plus/icons-vue'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

function handleLogout(): void {
  auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <section class="workspace">
    <div>
      <el-icon :size="32" color="var(--teal)"><Lock /></el-icon>
      <h1>尚未开通工作权限</h1>
      <p>账号 {{ auth.user?.username }} 目前仅可登录。请联系管理员开通知识问答或文档导入权限。</p>
      <el-button type="primary" @click="handleLogout">切换账号</el-button>
    </div>
  </section>
</template>
<style scoped>
.workspace {
  display: grid;
  place-items: center;
  padding: 40px 24px;
  min-height: 100%;
  background: white;
}
.workspace div {
  text-align: center;
  max-width: 370px;
  overflow-wrap: anywhere;
}
h1 {
  margin: 20px 0 12px;
  font-size: 24px;
}
p {
  color: var(--muted);
  margin: 0 0 26px;
}
</style>
