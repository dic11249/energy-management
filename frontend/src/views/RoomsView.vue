<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Delete, Edit, Plus, Refresh, Search, Tickets } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import * as roomsApi from '@/api/rooms'
import type { Room } from '@/api/rooms'
import { METER_STATUS, type MeterStatus } from '@/api/meters'

const rooms = ref<Room[]>([])
const loading = ref(false)
const keyword = ref('')

async function load() {
  loading.value = true
  try {
    rooms.value = await roomsApi.listRooms(keyword.value.trim())
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入房間失敗'))
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ---------- 顯示格式 ----------

const currency = new Intl.NumberFormat('zh-TW', { style: 'currency', currency: 'TWD', maximumFractionDigits: 0 })
const dateFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'medium' })
const dateTimeFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'short', timeStyle: 'short' })

const occupiedCount = computed(() => rooms.value.filter((r) => r.current_tenant).length)

// ---------- 新增／編輯 ----------

const dialogVisible = ref(false)
const editing = ref<Room | null>(null)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ name: '', monthly_rent: 0, description: '' })

const rules: FormRules<typeof form> = {
  name: [
    { required: true, whitespace: true, message: '請輸入房間名稱', trigger: 'blur' },
    { max: 50, message: '最多 50 個字', trigger: 'blur' },
  ],
  monthly_rent: [{ required: true, type: 'number', min: 0, message: '請輸入月租金', trigger: 'blur' }],
  description: [{ max: 500, message: '最多 500 個字', trigger: 'blur' }],
}

function openCreate() {
  editing.value = null
  Object.assign(form, { name: '', monthly_rent: 0, description: '' })
  dialogVisible.value = true
}

function openEdit(room: Room) {
  editing.value = room
  Object.assign(form, { name: room.name, monthly_rent: room.monthly_rent, description: room.description ?? '' })
  dialogVisible.value = true
}

async function onSave() {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  const payload = {
    name: form.name.trim(),
    monthly_rent: form.monthly_rent,
    description: form.description.trim() || null,
  }
  saving.value = true
  try {
    if (editing.value) {
      await roomsApi.updateRoom(editing.value.id, payload)
      ElMessage.success('房間已更新')
    } else {
      await roomsApi.createRoom(payload)
      ElMessage.success('房間已新增')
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

async function onDelete(room: Room) {
  const meterNote = room.meter ? `\n安裝的電表 ${room.meter.serial_no} 會變成未分配。` : ''
  try {
    await ElMessageBox.confirm(`確定要刪除房間「${room.name}」嗎？此操作無法復原。${meterNote}`, '刪除房間', {
      confirmButtonText: '刪除',
      cancelButtonText: '取消',
      type: 'warning',
      confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  try {
    await roomsApi.deleteRoom(room.id)
    ElMessage.success('房間已刪除')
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
          <span class="title">房間管理</span>
          <span class="summary">共 {{ rooms.length }} 間，入住中 {{ occupiedCount }} 間</span>
        </div>
        <div class="toolbar">
          <el-input
            v-model="keyword"
            :prefix-icon="Search"
            placeholder="搜尋名稱或說明"
            clearable
            class="search"
            @keyup.enter="load"
            @clear="load"
          />
          <el-button :icon="Refresh" @click="load">重新整理</el-button>
          <el-button type="primary" :icon="Plus" @click="openCreate">新增房間</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="loading" :data="rooms" row-key="id" stripe>
      <el-table-column prop="name" label="房間" min-width="100" fixed />
      <el-table-column label="月租金" min-width="110" align="right">
        <template #default="{ row }">{{ currency.format(row.monthly_rent) }}</template>
      </el-table-column>
      <el-table-column label="目前租客" min-width="160">
        <template #default="{ row }">
          <template v-if="row.current_tenant">
            <div>{{ row.current_tenant.name }}</div>
            <div class="sub">{{ dateFmt.format(new Date(row.current_tenant.move_in_at)) }} 遷入</div>
          </template>
          <el-tag v-else type="info" effect="plain">空房</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="電表" min-width="160">
        <template #default="{ row }">
          <template v-if="row.meter">
            <span class="meter">{{ row.meter.serial_no }}</span>
            <el-tag :type="METER_STATUS[row.meter.status as MeterStatus].type" size="small">
              {{ METER_STATUS[row.meter.status as MeterStatus].label }}
            </el-tag>
          </template>
          <span v-else class="sub">未安裝</span>
        </template>
      </el-table-column>
      <el-table-column prop="description" label="說明" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ row.description ?? '—' }}</template>
      </el-table-column>
      <el-table-column label="最後更新" min-width="150">
        <template #default="{ row }">{{ dateTimeFmt.format(new Date(row.updated_at)) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="250" fixed="right">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button link type="primary" :icon="Tickets" @click="$router.push({ name: 'occupancies', query: { room_id: row.id } })">
              入住紀錄
            </el-button>
            <el-button link type="primary" :icon="Edit" @click="openEdit(row)">編輯</el-button>
            <el-button link type="danger" :icon="Delete" @click="onDelete(row)">刪除</el-button>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <el-empty :description="keyword ? '找不到符合的房間' : '尚未建立房間'" :image-size="80" />
      </template>
    </el-table>
  </el-card>

  <el-dialog
    v-model="dialogVisible"
    :title="editing ? `編輯房間：${editing.name}` : '新增房間'"
    width="min(480px, 92vw)"
    :close-on-click-modal="false"
    @closed="formRef?.clearValidate()"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px" @submit.prevent="onSave">
      <el-form-item label="名稱" prop="name">
        <el-input v-model="form.name" placeholder="例如 301" maxlength="50" />
      </el-form-item>
      <el-form-item label="月租金" prop="monthly_rent">
        <el-input-number
          v-model="form.monthly_rent"
          :min="0"
          :max="10000000"
          :step="500"
          :controls="false"
          class="rent"
        />
        <span class="unit">元</span>
      </el-form-item>
      <el-form-item label="說明" prop="description">
        <el-input
          v-model="form.description"
          type="textarea"
          :rows="3"
          maxlength="500"
          show-word-limit
          placeholder="選填，例如坪數、設備"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="onSave">儲存</el-button>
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

.sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.meter {
  margin-right: 6px;
  font-family: ui-monospace, Consolas, monospace;
}

.rent {
  width: 160px;
}

.unit {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
}

@media (max-width: 640px) {
  .search {
    width: 100%;
  }
}
</style>
