<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { authApi } from '@/api/auth'
import { ApiError } from '@/api/client'
import {
  ALL_PERMISSIONS,
  PERMISSION_LABELS,
  type PermissionCode,
} from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const activeTab = ref<'login' | 'register'>('login')

// ------------------------------------------------------------------ 登录
const loginForm = reactive({
  username: '',
  password: '',
  permissions: [...ALL_PERMISSIONS] as PermissionCode[],
})
const loginLoading = ref(false)
const mockPermissions = ref(false)

onMounted(async () => {
  try {
    mockPermissions.value = (await authApi.options()).mock_permissions
  } catch {
    // 接口不可用时保持普通登录。
  }
})

async function handleLogin(): Promise<void> {
  loginLoading.value = true
  try {
    await auth.login(
      loginForm.username,
      loginForm.password,
      mockPermissions.value ? loginForm.permissions : undefined,
    )
    ElMessage.success(`欢迎回来，${loginForm.username}`)
    await router.push(auth.landingPath)
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '登录失败')
  } finally {
    loginLoading.value = false
  }
}

// ------------------------------------------------------------------ 创建用户
const registerForm = reactive({
  username: '',
  password: '',
  authorizer_username: 'admin',
  authorizer_password: '',
})
const registerLoading = ref(false)

async function handleRegister(): Promise<void> {
  registerLoading.value = true
  try {
    const created = await authApi.createUser({ ...registerForm })
    ElMessage.success(`已创建用户 ${created.username}，权限：${created.permissions.join(' / ')}`)
    loginForm.username = created.username
    loginForm.password = registerForm.password
    loginForm.permissions = created.permissions as PermissionCode[]
    registerForm.username = ''
    registerForm.password = ''
    activeTab.value = 'login'
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '创建失败')
  } finally {
    registerLoading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="card">
      <div class="head">
        <div class="brand">◆ fina-rag</div>
        <p class="sub">金融领域 RAG 知识库检索系统</p>
      </div>

      <el-tabs v-model="activeTab" class="tabs">
        <!-- 登录 -->
        <el-tab-pane label="登录" name="login">
          <el-form :model="loginForm" label-position="top" @submit.prevent="handleLogin">
            <el-form-item label="用户名">
              <el-input v-model="loginForm.username" placeholder="admin" autocomplete="username" />
            </el-form-item>

            <el-form-item label="密码">
              <el-input
                v-model="loginForm.password"
                type="password"
                show-password
                placeholder="请输入密码"
                autocomplete="current-password"
                @keyup.enter="handleLogin"
              />
            </el-form-item>

            <el-form-item v-if="mockPermissions" label="模拟权限（仅可减少已有权限）">
              <el-checkbox-group v-model="loginForm.permissions">
                <el-checkbox v-for="code in ALL_PERMISSIONS" :key="code" :value="code">
                  {{ PERMISSION_LABELS[code] }}
                </el-checkbox>
              </el-checkbox-group>
              <div class="hint">
                取消「登录」后点击登录会被拒绝；取消「检索」或「导入」则登录后看不到对应页面。
              </div>
            </el-form-item>

            <el-button
              type="primary"
              class="submit"
              :loading="loginLoading"
              @click="handleLogin"
            >
              登录
            </el-button>
          </el-form>
        </el-tab-pane>

        <!-- 创建用户 -->
        <el-tab-pane label="创建用户" name="register">
          <el-form :model="registerForm" label-position="top" @submit.prevent="handleRegister">
            <el-form-item label="新用户名">
              <el-input v-model="registerForm.username" placeholder="至少 3 个字符" />
            </el-form-item>

            <el-form-item label="新密码">
              <el-input
                v-model="registerForm.password"
                type="password"
                show-password
                placeholder="至少 6 个字符"
              />
            </el-form-item>

            <el-divider>授权账号</el-divider>

            <el-form-item label="授权用户名">
              <el-input v-model="registerForm.authorizer_username" />
            </el-form-item>

            <el-form-item label="授权密码">
              <el-input
                v-model="registerForm.authorizer_password"
                type="password"
                show-password
                placeholder="该账号必须具备「创建用户」权限"
                @keyup.enter="handleRegister"
              />
            </el-form-item>

            <div class="hint">
              新建用户默认只有「登录」与「检索」权限，不含导入与创建用户。
            </div>

            <el-button
              type="primary"
              class="submit"
              :loading="registerLoading"
              @click="handleRegister"
            >
              创建
            </el-button>
          </el-form>
        </el-tab-pane>
      </el-tabs>

      <div v-if="mockPermissions" class="foot">开发模式：默认账号 admin / admin123，用户数据存于后端进程内存</div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  padding: 40px 20px;
  background: var(--paper);
}

/* 左侧松绿面板通高，右侧表单；靠 grid 拆栏，不改模板结构 */
.card {
  display: grid;
  grid-template-columns: 280px minmax(340px, 400px);
  grid-template-rows: auto 1fr auto;
  grid-template-areas:
    'head tabs'
    'head tabs'
    'head foot';
  width: 100%;
  max-width: 680px;
  background: var(--sheet);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  overflow: hidden;
}

/* 全站唯一的大面积色块：凹版油墨的绿 + 极淡的横向刻线 */
.head {
  grid-area: head;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 28px 26px;
  color: #fff;
  background:
    repeating-linear-gradient(0deg, rgb(255 255 255 / 4%) 0 1px, transparent 1px 6px),
    linear-gradient(165deg, #12705d 0%, #0a463a 100%);
}

.head::before {
  content: '';
  display: block;
  width: 26px;
  height: 2px;
  margin-bottom: 18px;
  background: #c9a455;
}

.brand {
  font-size: var(--t-xl);
  font-weight: 600;
  letter-spacing: 0.01em;
  color: #fff;
}

.sub {
  margin-top: 8px;
  font-size: var(--t-sm);
  line-height: 1.6;
  color: rgb(255 255 255 / 72%);
}

.tabs {
  grid-area: tabs;
  padding: 30px 32px 12px;
}

.tabs :deep(.el-tabs__header) {
  margin-bottom: 22px;
}

.tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: var(--rule);
}

.tabs :deep(.el-tabs__item) {
  font-size: var(--t-base);
  color: var(--ink-3);
}

.tabs :deep(.el-tabs__item.is-active) {
  color: var(--pine);
  font-weight: 600;
}

.tabs :deep(.el-tabs__active-bar) {
  height: 2px;
  background: var(--pine);
}

.tabs :deep(.el-form-item) {
  margin-bottom: 18px;
}

.tabs :deep(.el-form-item__label) {
  padding-bottom: 6px;
  font-size: var(--t-sm);
  line-height: 1.5;
  color: var(--ink-2);
}

.tabs :deep(.el-divider) {
  margin: 4px 0 18px;
}

.hint {
  margin-top: 8px;
  font-size: var(--t-xs);
  line-height: 1.7;
  color: var(--ink-3);
}

.submit {
  width: 100%;
  height: 40px;
  margin-top: 6px;
  font-size: var(--t-base);
}

.foot {
  grid-area: foot;
  margin: 0 32px;
  padding: 14px 0 22px;
  border-top: 1px solid var(--rule-soft);
  font-size: var(--t-xs);
  line-height: 1.6;
  color: var(--ink-3);
}

@media (max-width: 720px) {
  .login-page {
    padding: 24px 16px;
  }

  .card {
    /* minmax(0, 1fr)：否则轨道会被内容的最小宽度撑开，卡片溢出视口 */
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto auto auto;
    grid-template-areas:
      'head'
      'tabs'
      'foot';
  }

  .head,
  .tabs,
  .foot {
    min-width: 0;
  }

  .head {
    padding: 22px 24px;
  }

  .tabs {
    padding: 24px 24px 8px;
  }

  .foot {
    margin: 0 24px;
  }
}
</style>
