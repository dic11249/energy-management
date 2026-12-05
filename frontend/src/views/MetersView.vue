<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { DataLine, Delete, Edit, Plus, Refresh, Search } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import * as metersApi from '@/api/meters'
import { METER_STATUS, type Meter, type MeterStatus } from '@/api/meters'
import { listRooms, type Room } from '@/api/rooms'
import MeterLiveDrawer from '@/components/MeterLiveDrawer.vue'
import { relativeTime, useNow, usePolling } from '@/composables/usePolling'

const meters = ref<Meter[]>([])
const loading = ref(false)
// el-select 清除後的值是 undefined（不是 ''），兩者都視為不篩選
const filters = reactive<{ q: string; status?: MeterStatus | ''; assigned?: 'yes' | 'no' | '' }>({
  q: '',
  status: '',
  assigned: '',
})

function fetchMeters() {
  return metersApi.listMeters({
    q: filters.q.trim() || undefined,
    status: filters.status || undefined,
    assigned: filters.assigned ? filters.assigned === 'yes' : undefined,
  })
}

async function load() {
  loading.value = true
  try {
    meters.value = await fetchMeters()
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入電表失敗'))
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ---------- 即時更新 ----------

// 電表每 5 秒送一次讀值，列表跟著每 5 秒更新；不顯示 loading，失敗時下一輪再試
const autoRefresh = ref(true)
usePolling(
  async () => {
    if (loading.value) return
    try {
      meters.value = await fetchMeters()
    } catch {
      // 不跳錯誤訊息，避免每 5 秒彈一次
    }
  },
  5000,
  autoRefresh,
)

const now = useNow()
// 讀值超過這麼久沒更新就標示為延遲
const STALE_MS = 30_000
const isStale = (m: Meter) =>
  m.status === 'online' && (!m.latest_reading || now.value - new Date(m.latest_reading.ts).getTime() > STALE_MS)

const dateTimeFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'short', timeStyle: 'medium' })
const formatTime = (value: string | null) => (value ? dateTimeFmt.format(new Date(value)) : '—')

const totalPower = computed(() =>
  meters.value.reduce((sum, m) => sum + (m.status === 'online' ? (m.latest_reading?.power ?? 0) : 0), 0),
)

// 即時資訊抽屜
const liveVisible = ref(false)
const liveMeter = ref<Meter | null>(null)
function openLive(meter: Meter) {
  liveMeter.value = meter
  liveVisible.value = true
}

const onlineCount = computed(() => meters.value.filter((m) => m.status === 'online').length)
const unassignedCount = computed(() => meters.value.filter((m) => !m.room).length)

// ---------- 新增／編輯 ----------

const dialogVisible = ref(false)
const editing = ref<Meter | null>(null)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive<{ serial_no: string; name: string; room_id?: number | null }>({
  serial_no: '',
  name: '',
  room_id: null,
})

// 房間選單：已安裝其他電表的房間不能選
const rooms = ref<Room[]>([])
const roomsLoading = ref(false)

async function loadRooms() {
  roomsLoading.value = true
  try {
    rooms.value = await listRooms()
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入房間失敗'))
  } finally {
    roomsLoading.value = false
  }
}

const roomOptions = computed(() =>
  rooms.value.map((r) => {
    const taken = r.meter !== null && r.meter.id !== editing.value?.id
    return { value: r.id, label: r.name, taken, meterSerial: r.meter?.serial_no }
  }),
)

const rules: FormRules<typeof form> = {
  serial_no: [
    { required: true, whitespace: true, message: '請輸入序號', trigger: 'blur' },
    { max: 50, message: '最多 50 個字', trigger: 'blur' },
    // 與後端一致：序號會用在 MQTT topic，不可含 / + # 與空白
    { pattern: /^\s*[A-Za-z0-9_-]+\s*$/, message: '只能使用英數字、- 與 _', trigger: 'blur' },
  ],
  name: [{ max: 50, message: '最多 50 個字', trigger: 'blur' }],
}

function openCreate() {
  editing.value = null
  Object.assign(form, { serial_no: '', name: '', room_id: null })
  dialogVisible.value = true
  loadRooms()
}

function openEdit(meter: Meter) {
  editing.value = meter
  Object.assign(form, { serial_no: meter.serial_no, name: meter.name ?? '', room_id: meter.room?.id ?? null })
  dialogVisible.value = true
  loadRooms()
}

async function onSave() {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  const payload = {
    serial_no: form.serial_no.trim(),
    name: form.name.trim() || null,
    room_id: form.room_id ?? null,
  }
  saving.value = true
  try {
    if (editing.value) {
      await metersApi.updateMeter(editing.value.id, payload)
      ElMessage.success('電表已更新')
    } else {
      await metersApi.createMeter(payload)
      ElMessage.success('電表已新增')
    }
    dialogVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(errorMessage(e, '儲存失敗'))
  } finally {
    saving.value = false
  }
}

// ---------- 刪除 ----------

async function onDelete(meter: Meter) {
  const roomNote = meter.room ? `\n此電表目前安裝在房間 ${meter.room.name}。` : ''
  try {
    await ElMessageBox.confirm(
      `確定要刪除電表「${meter.serial_no}」嗎？此操作無法復原。${roomNote}\n已有用電紀錄的電表無法刪除，請改為未分配。`,
      '刪除電表',
      { confirmButtonText: '刪除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  try {
    await metersApi.deleteMeter(meter.id)
    ElMessage.success('電表已刪除')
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
          <span class="title">電表管理</span>
          <span class="summary">
            共 {{ meters.length }} 台，在線 {{ onlineCount }} 台，未分配 {{ unassignedCount }} 台，
            在線總功率 {{ totalPower.toFixed(2) }} kW
          </span>
        </div>
        <div class="toolbar">
          <el-input
            v-model="filters.q"
            :prefix-icon="Search"
            placeholder="搜尋序號、名稱、房間"
            clearable
            class="search"
            @keyup.enter="load"
            @clear="load"
          />
          <el-select v-model="filters.status" placeholder="全部狀態" clearable class="filter" @change="load">
            <el-option v-for="(s, value) in METER_STATUS" :key="value" :label="s.label" :value="value" />
          </el-select>
          <el-select v-model="filters.assigned" placeholder="全部分配" clearable class="filter" @change="load">
            <el-option label="已分配" value="yes" />
            <el-option label="未分配" value="no" />
          </el-select>
          <el-switch v-model="autoRefresh" active-text="每 5 秒更新" class="auto-refresh" />
          <el-button :icon="Refresh" @click="load">重新整理</el-button>
          <el-button type="primary" :icon="Plus" @click="openCreate">新增電表</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="loading" :data="meters" row-key="id" stripe>
      <el-table-column label="序號" min-width="110" fixed>
        <template #default="{ row }"><span class="serial">{{ row.serial_no }}</span></template>
      </el-table-column>
      <el-table-column label="名稱" min-width="100">
        <template #default="{ row }">{{ row.name ?? '—' }}</template>
      </el-table-column>
      <el-table-column label="房間" min-width="80">
        <template #default="{ row }">
          <span v-if="row.room">{{ row.room.name }}</span>
          <el-tag v-else type="info" effect="plain">未分配</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="狀態" width="110">
        <template #default="{ row }">
          <div class="status-cell">
            <el-tag :type="METER_STATUS[row.status as MeterStatus].type" size="small">
              {{ METER_STATUS[row.status as MeterStatus].label }}
            </el-tag>
            <el-tooltip v-if="isStale(row)" content="超過 30 秒沒有收到新讀值" placement="top">
              <el-tag type="warning" size="small" effect="plain">延遲</el-tag>
            </el-tooltip>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="功率 (kW)" width="100" align="right">
        <template #default="{ row }">
          <span class="num strong">{{ row.latest_reading ? row.latest_reading.power.toFixed(2) : '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="電壓 / 電流" width="140" align="right">
        <template #default="{ row }">
          <span v-if="row.latest_reading" class="num">
            {{ row.latest_reading.voltage.toFixed(1) }} V / {{ row.latest_reading.current.toFixed(2) }} A
          </span>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="累積度數 (kWh)" width="130" align="right">
        <template #default="{ row }">
          <span class="num">{{
            row.latest_reading
              ? row.latest_reading.energy_total.toLocaleString('zh-TW', { minimumFractionDigits: 3 })
              : '—'
          }}</span>
        </template>
      </el-table-column>
      <el-table-column label="最後訊息" min-width="90">
        <template #default="{ row }">
          <el-tooltip v-if="row.last_seen_at" :content="formatTime(row.last_seen_at)" placement="top">
            <span>{{ relativeTime(row.last_seen_at, now) }}</span>
          </el-tooltip>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220" fixed="right">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button link type="primary" :icon="DataLine" @click="openLive(row)">即時</el-button>
            <el-button link type="primary" :icon="Edit" @click="openEdit(row)">編輯</el-button>
            <el-button link type="danger" :icon="Delete" @click="onDelete(row)">刪除</el-button>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <el-empty description="找不到符合的電表" :image-size="80" />
      </template>
    </el-table>
  </el-card>

  <el-dialog
    v-model="dialogVisible"
    :title="editing ? `編輯電表：${editing.serial_no}` : '新增電表'"
    width="min(480px, 92vw)"
    :close-on-click-modal="false"
    @closed="formRef?.clearValidate()"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px" @submit.prevent="onSave">
      <el-form-item label="序號" prop="serial_no">
        <el-input v-model="form.serial_no" placeholder="例如 MTR-0001" maxlength="50" />
        <div class="hint">需與電表 MQTT 訊息中的 meter_id 相同</div>
      </el-form-item>
      <el-form-item label="名稱" prop="name">
        <el-input v-model="form.name" placeholder="選填" maxlength="50" />
      </el-form-item>
      <el-form-item label="房間" prop="room_id">
        <el-select
          v-model="form.room_id"
          :loading="roomsLoading"
          placeholder="未分配"
          clearable
          filterable
          class="room-select"
        >
          <el-option
            v-for="opt in roomOptions"
            :key="opt.value"
            :label="opt.label"
            :value="opt.value"
            :disabled="opt.taken"
          >
            <span>{{ opt.label }}</span>
            <span v-if="opt.taken" class="option-note">已安裝 {{ opt.meterSerial }}</span>
          </el-option>
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="onSave">儲存</el-button>
    </template>
  </el-dialog>

  <MeterLiveDrawer v-model="liveVisible" :meter="liveMeter" />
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

.serial {
  font-family: ui-monospace, Consolas, monospace;
}

.num {
  font-variant-numeric: tabular-nums;
}

.strong {
  font-weight: 600;
}

.status-cell {
  display: flex;
  gap: 4px;
}

.auto-refresh {
  margin-right: 4px;
}

.hint {
  width: 100%;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.room-select {
  width: 100%;
}

.option-note {
  float: right;
  margin-left: 12px;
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
