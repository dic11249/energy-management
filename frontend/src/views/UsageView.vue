<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import { listRooms, type Room } from '@/api/rooms'
import {
  GRANULARITY_LABELS,
  getOccupancyUsage,
  getUsage,
  type Granularity,
  type OccupancyUsage,
  type Usage,
} from '@/api/usage'
import { listUsers, type UserDetail } from '@/api/users'
import BarChart, { type Bar } from '@/components/BarChart.vue'

const route = useRoute()
const router = useRouter()

// ---------- 日期工具（以瀏覽器的本地時間為準，日期字串格式 YYYY-MM-DD） ----------

const DAY_MS = 24 * 60 * 60 * 1000
const pad = (n: number) => String(n).padStart(2, '0')
const toDateStr = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
function parseDate(s: string): Date {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y!, m! - 1, d)
}
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
const isDateStr = (v: unknown): v is string => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)

function todayDate() {
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), now.getDate())
}

/** 依區間天數自動選擇切分單位。 */
function defaultGranularity(from: string, to: string): Granularity {
  const days = (parseDate(to).getTime() - parseDate(from).getTime()) / DAY_MS + 1
  if (days <= 2) return 'hour'
  if (days <= 92) return 'day'
  return 'month'
}

// ---------- 篩選條件（同步到網址，重新整理或分享連結時保留） ----------

const q = route.query
const thisMonthStart = new Date(todayDate().getFullYear(), todayDate().getMonth(), 1)
const initFrom = isDateStr(q.from) ? q.from : toDateStr(thisMonthStart)
const initTo = isDateStr(q.to) ? q.to : toDateStr(todayDate())
const toIds = (v: unknown) =>
  ([] as unknown[]).concat(v ?? []).filter((x): x is string => typeof x === 'string' && /^\d+$/.test(x)).map(Number)

const filters = reactive<{ range: [string, string]; granularity: Granularity; roomIds: number[]; userId?: number }>({
  range: [initFrom, initTo],
  granularity: (['hour', 'day', 'month'] as const).find((g) => g === q.g) ?? defaultGranularity(initFrom, initTo),
  roomIds: toIds(q.room),
  userId: toIds(q.user)[0],
})
const tab = ref<'rooms' | 'tenants'>(q.tab === 'tenants' ? 'tenants' : 'rooms')

const rangeDays = computed(() => (parseDate(filters.range[1]).getTime() - parseDate(filters.range[0]).getTime()) / DAY_MS + 1)
// 每小時最多約 41 天（後端一次最多切 1000 段）
const hourDisabled = computed(() => rangeDays.value > 41)

function onRangeChange(value: [string, string] | null) {
  // 清除日期時回到本月
  if (!value) filters.range = [toDateStr(thisMonthStart), toDateStr(todayDate())]
  filters.granularity = defaultGranularity(filters.range[0], filters.range[1])
}

const shortcuts = [
  { text: '今天', value: () => [todayDate(), todayDate()] },
  { text: '昨天', value: () => [addDays(todayDate(), -1), addDays(todayDate(), -1)] },
  { text: '最近 7 天', value: () => [addDays(todayDate(), -6), todayDate()] },
  { text: '最近 30 天', value: () => [addDays(todayDate(), -29), todayDate()] },
  { text: '本月', value: () => [thisMonthStart, todayDate()] },
  {
    text: '上月',
    value: () => {
      const t = todayDate()
      return [new Date(t.getFullYear(), t.getMonth() - 1, 1), new Date(t.getFullYear(), t.getMonth(), 0)]
    },
  },
  { text: '今年', value: () => [new Date(todayDate().getFullYear(), 0, 1), todayDate()] },
]
const disableFuture = (date: Date) => date.getTime() > todayDate().getTime()

// ---------- 下拉選單 ----------

const rooms = ref<Room[]>([])
const tenants = ref<UserDetail[]>([])

async function loadOptions() {
  try {
    ;[rooms.value, tenants.value] = await Promise.all([listRooms(), listUsers({ role: 'member' })])
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入房間或租客失敗'))
  }
}

// ---------- 查詢 ----------

const usage = ref<Usage | null>(null)
const occupancies = ref<OccupancyUsage[]>([])
const loading = ref(false)

async function load() {
  const query = {
    since: parseDate(filters.range[0]).toISOString(),
    until: addDays(parseDate(filters.range[1]), 1).toISOString(), // 結束日整天都算
    room_id: filters.roomIds.length ? filters.roomIds : undefined,
  }
  router.replace({
    query: {
      from: filters.range[0],
      to: filters.range[1],
      g: filters.granularity,
      room: filters.roomIds.map(String),
      user: filters.userId ? String(filters.userId) : undefined,
      tab: tab.value === 'tenants' ? 'tenants' : undefined,
    },
  })
  loading.value = true
  try {
    ;[usage.value, occupancies.value] = await Promise.all([
      getUsage({ ...query, granularity: filters.granularity }),
      getOccupancyUsage({ ...query, user_id: filters.userId }),
    ])
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入用電統計失敗'))
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  loadOptions()
  load()
})
watch(() => [filters.range, filters.granularity, filters.roomIds, filters.userId], load, { deep: true })
watch(tab, () => router.replace({ query: { ...route.query, tab: tab.value === 'tenants' ? 'tenants' : undefined } }))

// ---------- 顯示 ----------

// 小於 1 度時多留一位小數，0.002 度不會被顯示成 0.00
const kwh = (v: number) => {
  const digits = v !== 0 && Math.abs(v) < 1 ? 3 : 2
  return v.toLocaleString('zh-TW', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

const timeFmt = new Intl.DateTimeFormat('zh-TW', { hour: '2-digit', minute: '2-digit', hour12: false })
const dayFmt = new Intl.DateTimeFormat('zh-TW', { month: 'numeric', day: 'numeric', weekday: 'short' })
const monthFmt = new Intl.DateTimeFormat('zh-TW', { year: 'numeric', month: 'long' })
const dateTimeFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'medium', timeStyle: 'short' })

function bucketLabel(start: Date, g: Granularity): { label: string; title: string } {
  if (g === 'hour') {
    const label = start.getHours() === 0 ? `${start.getMonth() + 1}/${start.getDate()}` : String(start.getHours())
    return { label, title: `${dayFmt.format(start)} ${timeFmt.format(start)}` }
  }
  if (g === 'day') return { label: `${start.getMonth() + 1}/${start.getDate()}`, title: dayFmt.format(start) }
  return { label: `${start.getMonth() + 1} 月`, title: monthFmt.format(start) }
}

const bars = computed<Bar[]>(() => {
  const u = usage.value
  if (!u) return []
  return u.series.map((b) => {
    const { label, title } = bucketLabel(new Date(b.start), u.granularity)
    return { label, title, value: b.kwh }
  })
})
// x 軸標籤最多約 12 個
const labelEvery = computed(() => Math.max(1, Math.ceil(bars.value.length / 12)))

const unitLabel = computed(() => ({ hour: '小時', day: '日', month: '月' })[usage.value?.granularity ?? 'day'])
const peak = computed(() => {
  const u = usage.value
  if (!u?.series.length) return null
  const i = u.series.reduce((best, b, idx) => (b.kwh > u.series[best]!.kwh ? idx : best), 0)
  return { kwh: u.series[i]!.kwh, title: bars.value[i]!.title }
})
// 平均：以實際查詢的時間長度計算，最後一段只到現在時也不會被拉低
const average = computed(() => {
  const u = usage.value
  if (!u) return 0
  const hours = (new Date(u.until).getTime() - new Date(u.since).getTime()) / 3_600_000
  const perUnit = { hour: 1, day: 24, month: 24 * 30 }[u.granularity]
  return hours > 0 ? (u.total_kwh / hours) * perUnit : 0
})

const rangeText = computed(() => {
  const u = usage.value
  if (!u) return ''
  return `${dateTimeFmt.format(new Date(u.since))} ～ ${dateTimeFmt.format(new Date(u.until))}`
})

function periodDays(r: OccupancyUsage) {
  return (new Date(r.end).getTime() - new Date(r.start).getTime()) / DAY_MS
}
</script>

<template>
  <div class="usage-page">
    <el-card shadow="never">
      <template #header>
        <div class="header">
          <div>
            <span class="title">用電統計</span>
            <span v-if="usage" class="summary">{{ rangeText }}</span>
          </div>
          <el-button :icon="Refresh" :loading="loading" @click="load">重新整理</el-button>
        </div>
      </template>

      <div class="filters">
        <el-date-picker
          v-model="filters.range"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="～"
          start-placeholder="開始日期"
          end-placeholder="結束日期"
          :shortcuts="shortcuts"
          :disabled-date="disableFuture"
          :clearable="false"
          unlink-panels
          class="range"
          @change="onRangeChange"
        />
        <el-radio-group v-model="filters.granularity">
          <el-radio-button
            v-for="(label, g) in GRANULARITY_LABELS"
            :key="g"
            :value="g"
            :disabled="g === 'hour' && hourDisabled"
          >
            {{ label }}
          </el-radio-button>
        </el-radio-group>
        <el-select
          v-model="filters.roomIds"
          multiple
          collapse-tags
          collapse-tags-tooltip
          filterable
          clearable
          placeholder="全部房間"
          class="rooms"
        >
          <el-option v-for="r in rooms" :key="r.id" :label="r.name" :value="r.id" :disabled="!r.meter">
            <span>{{ r.name }}</span>
            <span v-if="!r.meter" class="option-note">未安裝電表</span>
          </el-option>
        </el-select>
      </div>
      <div v-if="hourDisabled" class="hint">區間超過 41 天時無法依每小時統計。</div>
    </el-card>

    <div v-loading="loading" class="results">
      <el-row :gutter="16">
        <el-col :xs="12" :lg="6">
          <el-card shadow="never" class="stat">
            <div class="stat-title">總用電</div>
            <div class="stat-value">{{ usage ? kwh(usage.total_kwh) : '—' }}<small>kWh</small></div>
            <div class="stat-sub">{{ filters.roomIds.length ? `${filters.roomIds.length} 間房間` : '全部電表' }}</div>
          </el-card>
        </el-col>
        <el-col :xs="12" :lg="6">
          <el-card shadow="never" class="stat">
            <div class="stat-title">平均每{{ unitLabel }}</div>
            <div class="stat-value">{{ usage ? kwh(average) : '—' }}<small>kWh</small></div>
            <div class="stat-sub">{{ unitLabel === '月' ? '以每月 30 天換算' : '依實際查詢時間換算' }}</div>
          </el-card>
        </el-col>
        <el-col :xs="12" :lg="6">
          <el-card shadow="never" class="stat">
            <div class="stat-title">最高的一{{ unitLabel === '小時' ? '小時' : unitLabel === '日' ? '天' : '個月' }}</div>
            <div class="stat-value">{{ peak ? kwh(peak.kwh) : '—' }}<small>kWh</small></div>
            <div class="stat-sub">{{ peak?.title ?? '—' }}</div>
          </el-card>
        </el-col>
        <el-col :xs="12" :lg="6">
          <el-card shadow="never" class="stat">
            <div class="stat-title">納入計算的電表</div>
            <div class="stat-value">{{ usage?.meter_count ?? '—' }}<small>台</small></div>
            <div class="stat-sub">依電表目前所在的房間</div>
          </el-card>
        </el-col>
      </el-row>

      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <span>{{ GRANULARITY_LABELS[filters.granularity] }}用電（kWh）</span>
            <span class="muted">頭尾不足一{{ unitLabel === '小時' ? '小時' : unitLabel === '日' ? '天' : '個月' }}的區間只算到查詢範圍內</span>
          </div>
        </template>
        <BarChart v-if="bars.length" :bars="bars" unit="kWh" :digits="3" :label-every="labelEvery" :height="260" />
        <el-empty v-else description="沒有資料" :image-size="60" />
      </el-card>

      <el-card shadow="never">
        <el-tabs v-model="tab">
          <el-tab-pane label="依電表／房間" name="rooms">
            <el-table :data="usage?.meters ?? []" row-key="meter_id" size="small">
              <el-table-column label="房間" min-width="90">
                <template #default="{ row }">
                  <span v-if="row.room_name">{{ row.room_name }}</span>
                  <el-tag v-else type="info" effect="plain" size="small">未分配</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="目前租客" min-width="100">
                <template #default="{ row }">{{ row.tenant_name ?? '—' }}</template>
              </el-table-column>
              <el-table-column label="電表" min-width="110">
                <template #default="{ row }"><span class="serial">{{ row.meter_serial_no }}</span></template>
              </el-table-column>
              <el-table-column label="用電" min-width="220">
                <template #default="{ row }">
                  <div class="usage">
                    <div class="usage-track"><div class="usage-fill" :style="{ width: `${row.share * 100}%` }" /></div>
                    <span class="num usage-value">{{ kwh(row.kwh) }} kWh</span>
                    <span class="num usage-share">{{ (row.share * 100).toFixed(1) }}%</span>
                  </div>
                </template>
              </el-table-column>
              <template #empty><el-empty description="沒有符合的電表" :image-size="60" /></template>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="依租客入住期間" name="tenants">
            <div class="tab-filters">
              <el-select v-model="filters.userId" filterable clearable placeholder="全部租客" class="tenant">
                <el-option v-for="t in tenants" :key="t.id" :label="t.name" :value="t.id">
                  <span>{{ t.name }}</span>
                  <span class="option-note">{{ t.email }}</span>
                </el-option>
              </el-select>
              <span class="muted">列出與查詢區間重疊的入住紀錄，只計算重疊的那段時間</span>
            </div>
            <el-table :data="occupancies" row-key="occupancy_id" size="small">
              <el-table-column label="租客" prop="tenant_name" min-width="90" />
              <el-table-column label="房間" prop="room_name" min-width="80" />
              <el-table-column label="入住期間" min-width="230">
                <template #default="{ row }">
                  {{ dateTimeFmt.format(new Date(row.move_in_at)) }} ～
                  <span v-if="row.move_out_at">{{ dateTimeFmt.format(new Date(row.move_out_at)) }}</span>
                  <el-tag v-else type="success" size="small">入住中</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="計算期間" min-width="230">
                <template #default="{ row }">
                  <span class="muted">
                    {{ dateTimeFmt.format(new Date(row.start)) }} ～ {{ dateTimeFmt.format(new Date(row.end)) }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="用電" width="120" align="right">
                <template #default="{ row }">
                  <span v-if="row.kwh !== null" class="num strong">{{ kwh(row.kwh) }} kWh</span>
                  <el-tooltip v-else content="房間沒有安裝電表" placement="top"><span>—</span></el-tooltip>
                </template>
              </el-table-column>
              <el-table-column label="平均每日" width="110" align="right">
                <template #default="{ row }">
                  <span v-if="row.kwh !== null && periodDays(row) >= 1" class="num">
                    {{ kwh(row.kwh / periodDays(row)) }} kWh
                  </span>
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
              <template #empty><el-empty description="這段期間沒有入住紀錄" :image-size="60" /></template>
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
.usage-page,
.results {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.header,
.card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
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

.filters,
.tab-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.tab-filters {
  margin-bottom: 12px;
}

.range {
  flex: 0 0 300px;
}

.rooms {
  width: 240px;
}

.tenant {
  width: 220px;
}

.hint,
.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.hint {
  margin-top: 8px;
}

.option-note {
  float: right;
  margin-left: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.el-row {
  row-gap: 16px;
}

.stat {
  height: 100%;
}

.stat-title {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.stat-value small {
  margin-left: 4px;
  font-size: 13px;
  font-weight: normal;
  color: var(--el-text-color-secondary);
}

.stat-sub {
  margin-top: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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

.usage {
  display: flex;
  align-items: center;
  gap: 8px;
}

.usage-track {
  flex: 1;
  height: 8px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
  overflow: hidden;
}

.usage-fill {
  height: 100%;
  border-radius: 4px;
  background: var(--el-color-primary);
}

.usage-value {
  min-width: 90px;
  text-align: right;
}

.usage-share {
  min-width: 48px;
  text-align: right;
  color: var(--el-text-color-secondary);
}

@media (max-width: 640px) {
  .range,
  .rooms,
  .tenant {
    flex: 1 1 100%;
    width: 100%;
  }
}
</style>
