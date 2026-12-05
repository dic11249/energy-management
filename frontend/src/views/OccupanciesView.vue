<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Plus, Refresh, Right } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import * as occApi from '@/api/occupancies'
import type { Occupancy } from '@/api/occupancies'
import { listRooms, type Room } from '@/api/rooms'
import { listUsers, type UserDetail } from '@/api/users'

const route = useRoute()

// ---------- 下拉選單資料（房間、租客） ----------

const rooms = ref<Room[]>([])
const tenants = ref<UserDetail[]>([])

async function loadOptions() {
  try {
    ;[rooms.value, tenants.value] = await Promise.all([listRooms(), listUsers({ role: 'member' })])
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入房間或租客失敗'))
  }
}

// ---------- 列表 ----------

const records = ref<Occupancy[]>([])
const loading = ref(false)
// 可從網址帶入篩選，例如 /occupancies?room_id=3；el-select 清除後的值是 undefined
const queryId = (v: unknown) => (typeof v === 'string' && /^\d+$/.test(v) ? Number(v) : undefined)
const filters = reactive<{ room_id?: number; user_id?: number; status?: 'current' | 'ended' | '' }>({
  room_id: queryId(route.query.room_id),
  user_id: queryId(route.query.user_id),
  status: '',
})

async function load() {
  loading.value = true
  try {
    records.value = await occApi.listOccupancies({
      room_id: filters.room_id,
      user_id: filters.user_id,
      current: filters.status ? filters.status === 'current' : undefined,
    })
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入紀錄失敗'))
  } finally {
    loading.value = false
  }
}

async function refreshAll() {
  await Promise.all([load(), loadOptions()])
}

onMounted(refreshAll)

const currentCount = computed(() => records.value.filter((r) => !r.move_out_at).length)

// ---------- 顯示格式 ----------

const dateTimeFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'medium', timeStyle: 'short' })
const formatTime = (value: string) => dateTimeFmt.format(new Date(value))
const DAY_MS = 24 * 60 * 60 * 1000

function duration(r: Occupancy) {
  const end = r.move_out_at ? new Date(r.move_out_at) : new Date()
  const days = Math.max(0, Math.floor((end.getTime() - new Date(r.move_in_at).getTime()) / DAY_MS))
  return days >= 1 ? `${days} 天` : '未滿 1 天'
}

// 日期選擇器：不能選未來的日期（後端也會檢查）
const disableFuture = (date: Date) => date.getTime() > Date.now()

// ---------- 遷入（含補登歷史紀錄） ----------

const inVisible = ref(false)
const inSaving = ref(false)
const inFormRef = ref<FormInstance>()
const inForm = reactive<{
  backfill: boolean
  room_id?: number
  user_id?: number
  move_in_at: Date | null
  move_out_at: Date | null
  note: string
}>({ backfill: false, room_id: undefined, user_id: undefined, move_in_at: null, move_out_at: null, note: '' })

// 目前入住：只能選空房、啟用中且沒有入住其他房間的租客；補登歷史紀錄則不限（期間重疊由後端檢查）
const roomOptions = computed(() =>
  rooms.value.map((r) => ({
    value: r.id,
    label: r.name,
    note: r.current_tenant ? `租客：${r.current_tenant.name}` : '空房',
    disabled: !inForm.backfill && r.current_tenant !== null,
  })),
)
const tenantOptions = computed(() =>
  tenants.value.map((u) => {
    const reason = !u.is_active ? '已停用' : u.current_room ? `入住 ${u.current_room.name}` : ''
    return {
      value: u.id,
      label: u.name,
      email: u.email,
      note: reason,
      disabled: !inForm.backfill && reason !== '',
    }
  }),
)

const inRules: FormRules<typeof inForm> = {
  room_id: [{ required: true, message: '請選擇房間', trigger: 'change' }],
  user_id: [{ required: true, message: '請選擇租客', trigger: 'change' }],
  move_in_at: [{ required: true, message: '請選擇遷入時間', trigger: 'change' }],
  move_out_at: [
    {
      validator: (_rule, value: Date | null, callback) => {
        if (!inForm.backfill) return callback()
        if (!value) return callback(new Error('請選擇遷出時間'))
        if (inForm.move_in_at && value <= inForm.move_in_at) return callback(new Error('遷出時間必須晚於遷入時間'))
        callback()
      },
      trigger: 'change',
    },
  ],
  note: [{ max: 500, message: '最多 500 個字', trigger: 'blur' }],
}

function openMoveIn(backfill = false) {
  Object.assign(inForm, {
    backfill,
    room_id: filters.room_id,
    user_id: filters.user_id,
    move_in_at: backfill ? null : new Date(),
    move_out_at: null,
    note: '',
  })
  inVisible.value = true
  loadOptions()
}

async function onMoveIn() {
  const valid = await inFormRef.value?.validate().catch(() => false)
  if (!valid || !inForm.room_id || !inForm.user_id || !inForm.move_in_at) return
  inSaving.value = true
  try {
    await occApi.moveIn({
      room_id: inForm.room_id,
      user_id: inForm.user_id,
      move_in_at: inForm.move_in_at.toISOString(),
      move_out_at: inForm.backfill && inForm.move_out_at ? inForm.move_out_at.toISOString() : undefined,
      note: inForm.note.trim() || null,
    })
    ElMessage.success(inForm.backfill ? '已補登入住紀錄' : '已辦理遷入')
    inVisible.value = false
    await refreshAll()
  } catch (e) {
    ElMessage.error(errorMessage(e, '辦理遷入失敗'))
  } finally {
    inSaving.value = false
  }
}

// ---------- 遷出 ----------

const outVisible = ref(false)
const outSaving = ref(false)
const outTarget = ref<Occupancy | null>(null)
const outFormRef = ref<FormInstance>()
const outForm = reactive<{ move_out_at: Date | null; note: string; deactivate_user: boolean }>({
  move_out_at: null,
  note: '',
  deactivate_user: false,
})

const outRules: FormRules<typeof outForm> = {
  move_out_at: [
    { required: true, message: '請選擇遷出時間', trigger: 'change' },
    {
      validator: (_rule, value: Date | null, callback) =>
        value && outTarget.value && value <= new Date(outTarget.value.move_in_at)
          ? callback(new Error('遷出時間必須晚於遷入時間'))
          : callback(),
      trigger: 'change',
    },
  ],
  note: [{ max: 500, message: '最多 500 個字', trigger: 'blur' }],
}

function openMoveOut(record: Occupancy) {
  outTarget.value = record
  Object.assign(outForm, { move_out_at: new Date(), note: '', deactivate_user: false })
  outVisible.value = true
}

async function onMoveOut() {
  const valid = await outFormRef.value?.validate().catch(() => false)
  if (!valid || !outTarget.value || !outForm.move_out_at) return
  outSaving.value = true
  try {
    await occApi.moveOut(outTarget.value.id, {
      move_out_at: outForm.move_out_at.toISOString(),
      note: outForm.note.trim() || null,
      deactivate_user: outForm.deactivate_user,
    })
    ElMessage.success('已辦理遷出')
    outVisible.value = false
    await refreshAll()
  } catch (e) {
    ElMessage.error(errorMessage(e, '辦理遷出失敗'))
  } finally {
    outSaving.value = false
  }
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <div>
          <span class="title">遷入遷出</span>
          <span class="summary">共 {{ records.length }} 筆，入住中 {{ currentCount }} 筆</span>
        </div>
        <div class="toolbar">
          <el-select v-model="filters.room_id" placeholder="全部房間" clearable filterable class="filter" @change="load">
            <el-option v-for="r in rooms" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
          <el-select v-model="filters.user_id" placeholder="全部租客" clearable filterable class="filter" @change="load">
            <el-option v-for="u in tenants" :key="u.id" :label="u.name" :value="u.id" />
          </el-select>
          <el-select v-model="filters.status" placeholder="全部狀態" clearable class="filter-sm" @change="load">
            <el-option label="入住中" value="current" />
            <el-option label="已遷出" value="ended" />
          </el-select>
          <el-button :icon="Refresh" @click="refreshAll">重新整理</el-button>
          <el-button @click="openMoveIn(true)">補登紀錄</el-button>
          <el-button type="primary" :icon="Plus" @click="openMoveIn()">辦理遷入</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="loading" :data="records" row-key="id" stripe>
      <el-table-column label="房間" min-width="90" fixed>
        <template #default="{ row }">{{ row.room.name }}</template>
      </el-table-column>
      <el-table-column label="租客" min-width="180">
        <template #default="{ row }">
          <div>
            {{ row.user.name }}
            <el-tag v-if="!row.user.is_active" type="info" size="small" effect="plain">已停用</el-tag>
          </div>
          <div class="sub">{{ row.user.email }}</div>
        </template>
      </el-table-column>
      <el-table-column label="遷入" min-width="150">
        <template #default="{ row }">{{ formatTime(row.move_in_at) }}</template>
      </el-table-column>
      <el-table-column label="遷出" min-width="150">
        <template #default="{ row }">
          <span v-if="row.move_out_at">{{ formatTime(row.move_out_at) }}</span>
          <el-tag v-else type="success">入住中</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="期間" width="100">
        <template #default="{ row }">{{ duration(row) }}</template>
      </el-table-column>
      <el-table-column prop="note" label="備註" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ row.note ?? '—' }}</template>
      </el-table-column>
      <el-table-column label="操作" width="120" fixed="right">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button v-if="!row.move_out_at" link type="warning" :icon="Right" @click="openMoveOut(row)">
              辦理遷出
            </el-button>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <el-empty description="沒有符合的紀錄" :image-size="80" />
      </template>
    </el-table>
  </el-card>

  <!-- 遷入／補登 -->
  <el-dialog
    v-model="inVisible"
    :title="inForm.backfill ? '補登入住紀錄' : '辦理遷入'"
    width="min(520px, 92vw)"
    :close-on-click-modal="false"
    @closed="inFormRef?.clearValidate()"
  >
    <el-alert
      v-if="inForm.backfill"
      type="info"
      :closable="false"
      show-icon
      title="補登已遷出的歷史紀錄；期間不可與該房間其他紀錄重疊"
      class="alert"
    />
    <el-form ref="inFormRef" :model="inForm" :rules="inRules" label-width="90px" @submit.prevent="onMoveIn">
      <el-form-item label="房間" prop="room_id">
        <el-select v-model="inForm.room_id" placeholder="選擇房間" filterable class="full">
          <el-option v-for="o in roomOptions" :key="o.value" :label="o.label" :value="o.value" :disabled="o.disabled">
            <span>{{ o.label }}</span>
            <span class="option-note">{{ o.note }}</span>
          </el-option>
        </el-select>
      </el-form-item>
      <el-form-item label="租客" prop="user_id">
        <el-select v-model="inForm.user_id" placeholder="選擇租客" filterable class="full">
          <el-option
            v-for="o in tenantOptions"
            :key="o.value"
            :label="`${o.label}（${o.email}）`"
            :value="o.value"
            :disabled="o.disabled"
          >
            <span>{{ o.label }}</span>
            <span class="option-email">{{ o.email }}</span>
            <span class="option-note">{{ o.note }}</span>
          </el-option>
        </el-select>
        <div v-if="!inForm.backfill" class="hint">只能選擇啟用中、目前沒有入住的租客；新租客請先到「使用者管理」建立</div>
      </el-form-item>
      <el-form-item label="遷入時間" prop="move_in_at">
        <el-date-picker
          v-model="inForm.move_in_at"
          type="datetime"
          placeholder="選擇遷入時間"
          format="YYYY-MM-DD HH:mm"
          :disabled-date="disableFuture"
          class="full"
        />
      </el-form-item>
      <el-form-item v-if="inForm.backfill" label="遷出時間" prop="move_out_at">
        <el-date-picker
          v-model="inForm.move_out_at"
          type="datetime"
          placeholder="選擇遷出時間"
          format="YYYY-MM-DD HH:mm"
          :disabled-date="disableFuture"
          class="full"
        />
      </el-form-item>
      <el-form-item label="備註" prop="note">
        <el-input v-model="inForm.note" type="textarea" :rows="2" maxlength="500" placeholder="選填，例如押金、合約期間" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="inVisible = false">取消</el-button>
      <el-button type="primary" :loading="inSaving" @click="onMoveIn">
        {{ inForm.backfill ? '補登' : '辦理遷入' }}
      </el-button>
    </template>
  </el-dialog>

  <!-- 遷出 -->
  <el-dialog
    v-model="outVisible"
    title="辦理遷出"
    width="min(480px, 92vw)"
    :close-on-click-modal="false"
    @closed="outFormRef?.clearValidate()"
  >
    <el-descriptions v-if="outTarget" :column="1" border size="small" class="alert">
      <el-descriptions-item label="房間">{{ outTarget.room.name }}</el-descriptions-item>
      <el-descriptions-item label="租客">{{ outTarget.user.name }}（{{ outTarget.user.email }}）</el-descriptions-item>
      <el-descriptions-item label="遷入時間">{{ formatTime(outTarget.move_in_at) }}</el-descriptions-item>
    </el-descriptions>
    <el-form ref="outFormRef" :model="outForm" :rules="outRules" label-width="90px" @submit.prevent="onMoveOut">
      <el-form-item label="遷出時間" prop="move_out_at">
        <el-date-picker
          v-model="outForm.move_out_at"
          type="datetime"
          format="YYYY-MM-DD HH:mm"
          :disabled-date="disableFuture"
          class="full"
        />
      </el-form-item>
      <el-form-item label="備註" prop="note">
        <el-input
          v-model="outForm.note"
          type="textarea"
          :rows="2"
          maxlength="500"
          :placeholder="outTarget?.note ? `留空則保留原備註：${outTarget.note}` : '選填，例如退租原因'"
        />
      </el-form-item>
      <el-form-item>
        <el-checkbox v-model="outForm.deactivate_user">同時停用租客帳號（停用後無法登入）</el-checkbox>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="outVisible = false">取消</el-button>
      <el-button type="warning" :loading="outSaving" @click="onMoveOut">辦理遷出</el-button>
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

.filter {
  width: 140px;
}

.filter-sm {
  width: 110px;
}

.full {
  width: 100%;
}

.sub,
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.hint {
  width: 100%;
  line-height: 1.6;
}

.alert {
  margin-bottom: 16px;
}

.option-email {
  margin-left: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.option-note {
  float: right;
  margin-left: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

@media (max-width: 640px) {
  .filter,
  .filter-sm {
    width: 100%;
  }
}
</style>
