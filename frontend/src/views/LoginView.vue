<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Lightning, Lock, Message } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ email: '', password: '' })

const rules: FormRules<typeof form> = {
  email: [
    { required: true, message: '請輸入 Email', trigger: 'blur' },
    { type: 'email', message: 'Email 格式不正確', trigger: 'blur' },
  ],
  password: [{ required: true, message: '請輸入密碼', trigger: 'blur' }],
}

async function onSubmit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  try {
    await auth.login(form.email.trim(), form.password)
    ElMessage.success(`歡迎回來，${auth.user?.name ?? ''}`)
    // 只接受站內路徑，避免被導到外部網址；租客帳號由路由守衛導到租客專區
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : ''
    router.replace(redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : { name: 'home' })
  } catch (e) {
    auth.logout()
    ElMessage.error(errorMessage(e, '登入失敗'))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card" shadow="always">
      <div class="brand">
        <div class="brand-icon">
          <el-icon :size="28"><Lightning /></el-icon>
        </div>
        <h1>能源管理後臺</h1>
        <p>請使用管理者帳號登入</p>
      </div>

      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="large"
        label-position="top"
        hide-required-asterisk
        @submit.prevent="onSubmit"
      >
        <el-form-item label="Email" prop="email">
          <el-input
            v-model="form.email"
            :prefix-icon="Message"
            placeholder="admin@example.com"
            autocomplete="username"
          />
        </el-form-item>
        <el-form-item label="密碼" prop="password">
          <el-input
            v-model="form.password"
            :prefix-icon="Lock"
            type="password"
            placeholder="請輸入密碼"
            autocomplete="current-password"
            show-password
          />
        </el-form-item>
        <el-button type="primary" native-type="submit" :loading="loading" class="submit">
          登入
        </el-button>
      </el-form>
      <div class="switch-link">
        租客請由 <router-link :to="{ name: 'portal-login' }">租客專區</router-link> 登入
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: linear-gradient(135deg, #1d3a5f 0%, #2f6f8f 55%, #3fa38a 100%);
}

.login-card {
  width: 100%;
  max-width: 400px;
  border-radius: 12px;
}

.login-card :deep(.el-card__body) {
  padding: 36px 32px 32px;
}

.brand {
  text-align: center;
  margin-bottom: 24px;
}

.brand-icon {
  width: 52px;
  height: 52px;
  margin: 0 auto 12px;
  display: grid;
  place-items: center;
  border-radius: 14px;
  color: #fff;
  background: var(--el-color-primary);
}

.brand h1 {
  margin: 0 0 6px;
  font-size: 22px;
  font-weight: 600;
}

.brand p {
  margin: 0;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.submit {
  width: 100%;
  margin-top: 8px;
}

.switch-link {
  margin-top: 20px;
  text-align: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.switch-link a {
  color: var(--el-color-primary);
  text-decoration: none;
}
</style>
