<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import BrandMark from '@/components/BrandMark.vue'
import SkylineArt from '@/components/SkylineArt.vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { authApi } from '@/api/auth'
import { ApiError } from '@/api/client'
import { ALL_PERMISSIONS, PERMISSION_LABELS, type PermissionCode } from '@/constants/permissions'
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
    registerForm.authorizer_password = ''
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
    <section class="cover">
      <BrandMark />
      <div class="intro">
        <h1>金融知识检索</h1>
        <p>从银行、证券与保险文档中查找答案，追溯原文。</p>
      </div>
      <SkylineArt class="city" />
    </section>
    <main>
      <div class="form-area">
        <h2>{{ activeTab === 'login' ? '欢迎回来' : '创建用户' }}</h2>
        <el-tabs v-model="activeTab" class="tabs">
          <!-- 登录 -->
          <el-tab-pane label="账号登录" name="login">
            <el-form :model="loginForm" label-position="top" @submit.prevent="handleLogin">
              <el-form-item label="用户名">
                <el-input
                  v-model="loginForm.username"
                  placeholder="请输入用户名"
                  autocomplete="username"
                />
              </el-form-item>

              <el-form-item label="密码">
                <el-input
                  v-model="loginForm.password"
                  type="password"
                  show-password
                  placeholder="请输入密码"
                  autocomplete="current-password"
                />
              </el-form-item>

              <el-form-item v-if="mockPermissions" label="模拟权限（仅可减少已有权限）">
                <el-checkbox-group v-model="loginForm.permissions">
                  <el-checkbox v-for="code in ALL_PERMISSIONS" :key="code" :value="code">
                    {{ PERMISSION_LABELS[code] }}
                  </el-checkbox>
                </el-checkbox-group>
                <div class="hint">需保留登录权限，其余选项决定可使用的功能。</div>
              </el-form-item>

              <el-button type="primary" class="submit" :loading="loginLoading" native-type="submit">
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
                />
              </el-form-item>

              <div class="hint">新账号默认可登录并使用知识问答。</div>

              <el-button
                type="primary"
                class="submit"
                :loading="registerLoading"
                native-type="submit"
              >
                创建
              </el-button>
            </el-form>
          </el-tab-pane>
        </el-tabs>

        <p v-if="mockPermissions" class="hint">
          开发环境默认账号 admin，密码 admin123。重启后清空内存数据。
        </p>
      </div>
    </main>
  </div>
</template>

<style scoped>
.login-page {
  display: grid;
  grid-template-columns: 52% 1fr;
  min-height: 100%;
  background: white;
}
.cover {
  display: flex;
  flex-direction: column;
  position: relative;
  isolation: isolate;
  background: linear-gradient(150deg, #082330, #103646 75%);
  padding: clamp(36px, 5vw, 88px);
  color: white;
  overflow: hidden;
}
.brand {
  font-size: 22px;
}
.intro {
  margin: auto 0;
  padding: 56px 0 min(34vw, 44vh);
}
.intro h1 {
  font: 600 clamp(38px, 3.8vw, 66px)/1.4 var(--serif);
  letter-spacing: 0.06em;
}
.intro p {
  margin-top: 17px;
  color: #d5e0e1;
  font-size: clamp(14px, 1.15vw, 19px);
  line-height: 1.9;
}
.city {
  color: var(--gold);
  width: 120%;
  position: absolute;
  bottom: 1%;
  right: -4%;
  z-index: -1;
  max-height: 54%;
}
main {
  display: flex;
  align-items: center;
  padding: 46px 8%;
}
.form-area {
  max-width: 380px;
  min-width: 0;
  width: 100%;
  margin: auto;
}
h2 {
  font-size: 30px;
  margin-bottom: 22px;
  letter-spacing: 0.025em;
}
.tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: var(--line);
}
.tabs :deep(.el-tabs__item) {
  font-size: 15px;
  height: 48px;
}
.tabs :deep(.el-tabs__header) {
  margin-bottom: 26px;
}
.tabs :deep(.el-form-item) {
  margin-bottom: 20px;
}
.tabs :deep(.el-form-item__label) {
  color: var(--ink);
}
.tabs :deep(.el-input__wrapper) {
  padding: 7px 15px;
}
.tabs :deep(.el-divider) {
  margin: 28px 0 20px;
}
.tabs :deep(.el-checkbox) {
  margin-right: 18px;
}
.hint {
  color: var(--muted);
  line-height: 1.7;
  font-size: 12px;
}
.submit {
  width: 100%;
  height: 46px;
  font-size: 15px;
  margin: 10px 0;
}
@media (max-width: 800px) {
  .login-page {
    display: block;
  }
  .cover {
    padding: 26px 8%;
    height: clamp(140px, 26vh, 220px);
  }
  .brand {
    font-size: 17px;
  }
  .city {
    width: 84%;
    max-height: 90%;
    bottom: -14%;
    right: -6%;
  }
  .intro {
    display: none;
  }
  main {
    padding: 34px 8%;
  }
  h2 {
    font-size: 25px;
    margin-bottom: 10px;
  }
}
</style>
