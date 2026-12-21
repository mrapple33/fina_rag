<script setup lang="ts">
import { reactive, ref } from 'vue'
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
  username: 'admin',
  password: 'admin123',
  permissions: [...ALL_PERMISSIONS] as PermissionCode[],
})
const loginLoading = ref(false)

async function handleLogin(): Promise<void> {
  loginLoading.value = true
  try {
    await auth.login(loginForm.username, loginForm.password, loginForm.permissions)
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
                placeholder="admin123"
                autocomplete="current-password"
                @keyup.enter="handleLogin"
              />
            </el-form-item>

            <el-form-item label="模拟权限（骨架阶段专用，可取消勾选以验证权限门禁）">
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

      <div class="foot">骨架阶段：默认账号 admin / admin123，用户数据存于后端进程内存</div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  padding: 32px 16px;
  background: linear-gradient(135deg, #e8f1ff 0%, #f5f7fa 60%);
}

.card {
  width: 100%;
  max-width: 460px;
  padding: 32px 36px 24px;
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 8px 32px rgb(0 0 0 / 8%);
}

.head {
  text-align: center;
  margin-bottom: 8px;
}

.brand {
  font-size: 22px;
  font-weight: 600;
  color: #409eff;
}

.sub {
  margin: 6px 0 0;
  font-size: 13px;
  color: #909399;
}

.hint {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: #909399;
}

.submit {
  width: 100%;
  margin-top: 8px;
}

.foot {
  margin-top: 16px;
  text-align: center;
  font-size: 12px;
  color: #c0c4cc;
}
</style>
