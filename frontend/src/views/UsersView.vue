<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Delete, Edit, Key, Plus, Refresh, Search } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import * as usersApi from '@/api/users'
import { ROLE_LABELS, type Role, type UserDetail } from '@/api/users'
import { useAuthStore } from '@/stores/auth'

// 與後端 UserService.MIN_PASSWORD_LENGTH 一致
const MIN_PASSWORD_LENGTH = 8

const auth = useAuthStore()
const isSelf = (u: UserDetail) => u.id === auth.user?.id

const users = ref<UserDetail[]>([])
const loading = ref(false)
// el-select 清除後的值是 undefined（不是 ''），兩者都視為不篩選
const filters = reactive<{ q: string; role?: Role | ''; status?: 'active' | 'inactive' | '' }>({
  q: '',
  role: '',
  status: '',
})

async function load() {
  loading.value = true
  try {
    users.value = await usersApi.listUsers({
      q: filters.q.trim() || undefined,
      role: filters.role || undefined,
      is_active: filters.status ? filters.status === 'active' : undefined,
    })
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入使用者失敗'))
  } finally {
    loading.value = false
  }
}

onMounted(load)

const dateFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'medium' })

// ---------- 啟用／停用 ----------

const toggling = ref<number | null>(null)

async function onToggleActive(user: UserDetail, value: string | number | boolean) {
  const active = Boolean(value)
  if (!active) {
    try {
      await ElMessageBox.confirm(
        `停用後「${user.name}」將無法登入，已登入的工作階段也會立即失效。`,
        '停用帳號',
        { confirmButtonText: '停用', cancelButtonText: '取消', type: 'warning' },
      )
    } catch {
      return
    }
  }
  toggling.value = user.id
  try {
    Object.assign(user, await usersApi.updateUser(user.id, { is_active: active }))
    ElMessage.success(active ? '帳號已啟用' : '帳號已停用')
    if (filters.status) await load() // 目前有依狀態篩選時，重新整理列表
  } catch (e) {
    ElMessage.error(errorMessage(e, '更新失敗'))
  } finally {
    toggling.value = null
  }
}

// ---------- 新增／編輯 ----------

const dialogVisible = ref(false)
const editing = ref<UserDetail | null>(null)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ email: '', name: '', phone: '', role: 'member' as Role, password: '' })

const passwordRules = [
  { required: true, message: '請輸入密碼', trigger: 'blur' },
  { min: MIN_PASSWORD_LENGTH, message: `密碼至少 ${MIN_PASSWORD_LENGTH} 個字元`, trigger: 'blur' },
  { max: 128, message: '密碼最多 128 個字元', trigger: 'blur' },
]

const rules: FormRules<typeof form> = {
  email: [
    { required: true, message: '請輸入 Email', trigger: 'blur' },
    { type: 'email', message: 'Email 格式不正確', trigger: 'blur' },
  ],
  name: [
    { required: true, whitespace: true, message: '請輸入姓名', trigger: 'blur' },
    { max: 50, message: '最多 50 個字', trigger: 'blur' },
  ],
  phone: [{ max: 30, message: '最多 30 個字', trigger: 'blur' }],
  password: passwordRules,
}

function openCreate() {
  editing.value = null
  Object.assign(form, { email: '', name: '', phone: '', role: 'member', password: '' })
  dialogVisible.value = true
}

function openEdit(user: UserDetail) {
  editing.value = user
  Object.assign(form, { email: user.email, name: user.name, phone: user.phone ?? '', role: user.role, password: '' })
  dialogVisible.value = true
}

async function onSave() {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  const base = {
    email: form.email.trim(),
    name: form.name.trim(),
    phone: form.phone.trim() || null,
    role: form.role,
  }
  saving.value = true
  try {
    if (editing.value) {
      await usersApi.updateUser(editing.value.id, base)
      ElMessage.success('使用者已更新')
      // 修改的是自己時，同步頁首顯示的姓名
      if (isSelf(editing.value)) await auth.loadUser()
    } else {
      await usersApi.createUser({ ...base, password: form.password })
      ElMessage.success('使用者已新增')
    }
    dialogVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(errorMessage(e, '儲存失敗'))
  } finally {
    saving.value = false
  }
}

// ---------- 重設密碼 ----------

const pwdVisible = ref(false)
const pwdTarget = ref<UserDetail | null>(null)
const pwdSaving = ref(false)
const pwdFormRef = ref<FormInstance>()
const pwdForm = reactive({ password: '', confirm: '' })
const pwdRules: FormRules<typeof pwdForm> = {
  password: passwordRules,
  confirm: [
    { required: true, message: '請再輸入一次密碼', trigger: 'blur' },
    {
      validator: (_rule, value, callback) =>
        value === pwdForm.password ? callback() : callback(new Error('兩次輸入的密碼不一致')),
      trigger: 'blur',
    },
  ],
}

function openResetPassword(user: UserDetail) {
  pwdTarget.value = user
  Object.assign(pwdForm, { password: '', confirm: '' })
  pwdVisible.value = true
}

async function onResetPassword() {
  const valid = await pwdFormRef.value?.validate().catch(() => false)
  if (!valid || !pwdTarget.value) return
  pwdSaving.value = true
  try {
    await usersApi.resetPassword(pwdTarget.value.id, pwdForm.password)
    ElMessage.success('密碼已重設')
    pwdVisible.value = false
  } catch (e) {
    ElMessage.error(errorMessage(e, '重設密碼失敗'))
  } finally {
    pwdSaving.value = false
  }
}

// ---------- 刪除 ----------

async function onDelete(user: UserDetail) {
  try {
    await ElMessageBox.confirm(
      `確定要刪除「${user.name}」（${user.email}）嗎？此操作無法復原。\n有入住紀錄的使用者無法刪除，請改為停用。`,
      '刪除使用者',
      { confirmButtonText: '刪除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  try {
    await usersApi.deleteUser(user.id)
    ElMessage.success('使用者已刪除')
    await load()
  } catch (e) {
    ElMessage.error(errorMessage(e, '刪除失敗'))
  }
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <div>
          <span class="title">使用者管理</span>
          <span class="summary">共 {{ users.length }} 位</span>
        </div>
        <div class="toolbar">
          <el-input
            v-model="filters.q"
            :prefix-icon="Search"
            placeholder="搜尋姓名、Email、電話"
            clearable
            class="search"
            @keyup.enter="load"
            @clear="load"
          />
          <el-select v-model="filters.role" placeholder="全部角色" clearable class="filter" @change="load">
            <el-option v-for="(label, value) in ROLE_LABELS" :key="value" :label="label" :value="value" />
          </el-select>
          <el-select v-model="filters.status" placeholder="全部狀態" clearable class="filter" @change="load">
            <el-option label="啟用中" value="active" />
            <el-option label="已停用" value="inactive" />
          </el-select>
          <el-button :icon="Refresh" @click="load">重新整理</el-button>
          <el-button type="primary" :icon="Plus" @click="openCreate">新增使用者</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="loading" :data="users" row-key="id" stripe>
      <el-table-column label="姓名" min-width="140" fixed>
        <template #default="{ row }">
          {{ row.name }}
          <el-tag v-if="isSelf(row)" size="small" effect="plain" class="self">自己</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="email" label="Email" min-width="200" show-overflow-tooltip />
      <el-table-column label="電話" min-width="120">
        <template #default="{ row }">{{ row.phone ?? '—' }}</template>
      </el-table-column>
      <el-table-column label="角色" width="100">
        <template #default="{ row }">
          <el-tag :type="row.role === 'admin' ? 'warning' : 'primary'" effect="light">
            {{ ROLE_LABELS[row.role as Role] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="目前入住" min-width="140">
        <template #default="{ row }">
          <template v-if="row.current_room">
            <div>{{ row.current_room.name }}</div>
            <div class="sub">{{ dateFmt.format(new Date(row.current_room.move_in_at)) }} 遷入</div>
          </template>
          <span v-else class="sub">—</span>
        </template>
      </el-table-column>
      <el-table-column label="啟用" width="90" align="center">
        <template #default="{ row }">
          <el-tooltip :disabled="!isSelf(row)" content="不能停用自己的帳號" placement="top">
            <el-switch
              :model-value="row.is_active"
              :disabled="isSelf(row)"
              :loading="toggling === row.id"
              @change="onToggleActive(row, $event)"
            />
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="建立日期" min-width="120">
        <template #default="{ row }">{{ dateFmt.format(new Date(row.created_at)) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="270" fixed="right">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button link type="primary" :icon="Edit" @click="openEdit(row)">編輯</el-button>
            <el-button link type="primary" :icon="Key" @click="openResetPassword(row)">重設密碼</el-button>
            <el-button link type="danger" :icon="Delete" :disabled="isSelf(row)" @click="onDelete(row)">
              刪除
            </el-button>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <el-empty description="找不到符合的使用者" :image-size="80" />
      </template>
    </el-table>
  </el-card>

  <!-- 新增／編輯 -->
  <el-dialog
    v-model="dialogVisible"
    :title="editing ? `編輯使用者：${editing.name}` : '新增使用者'"
    width="min(480px, 92vw)"
    :close-on-click-modal="false"
    @closed="formRef?.clearValidate()"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px" @submit.prevent="onSave">
      <el-form-item label="Email" prop="email">
        <el-input v-model="form.email" placeholder="登入帳號" autocomplete="off" />
      </el-form-item>
      <el-form-item label="姓名" prop="name">
        <el-input v-model="form.name" maxlength="50" />
      </el-form-item>
      <el-form-item label="電話" prop="phone">
        <el-input v-model="form.phone" placeholder="選填" maxlength="30" />
      </el-form-item>
      <el-form-item label="角色" prop="role">
        <el-radio-group v-model="form.role" :disabled="!!editing && isSelf(editing)">
          <el-radio-button v-for="(label, value) in ROLE_LABELS" :key="value" :value="value">
            {{ label }}
          </el-radio-button>
        </el-radio-group>
        <div v-if="editing && isSelf(editing)" class="hint">不能變更自己的角色</div>
      </el-form-item>
      <el-form-item v-if="!editing" label="密碼" prop="password">
        <el-input
          v-model="form.password"
          type="password"
          show-password
          autocomplete="new-password"
          :placeholder="`至少 ${MIN_PASSWORD_LENGTH} 個字元`"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="onSave">儲存</el-button>
    </template>
  </el-dialog>

  <!-- 重設密碼 -->
  <el-dialog
    v-model="pwdVisible"
    :title="`重設密碼：${pwdTarget?.name ?? ''}`"
    width="min(420px, 92vw)"
    :close-on-click-modal="false"
    @closed="pwdFormRef?.clearValidate()"
  >
    <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="90px" @submit.prevent="onResetPassword">
      <el-form-item label="新密碼" prop="password">
        <el-input
          v-model="pwdForm.password"
          type="password"
          show-password
          autocomplete="new-password"
          :placeholder="`至少 ${MIN_PASSWORD_LENGTH} 個字元`"
        />
      </el-form-item>
      <el-form-item label="確認密碼" prop="confirm">
        <el-input v-model="pwdForm.confirm" type="password" show-password autocomplete="new-password" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="pwdVisible = false">取消</el-button>
      <el-button type="primary" :loading="pwdSaving" @click="onResetPassword">重設</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.title {
  font-size: 16px;
  font-weight: 600;
}

.summary {
  margin-left: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.toolbar .el-button {
  margin-left: 0;
}

.search {
  width: 220px;
}

.filter {
  width: 120px;
}

.self {
  margin-left: 6px;
}

.sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.hint {
  width: 100%;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

@media (max-width: 640px) {
  .search,
  .filter {
    width: 100%;
  }
}
</style>
