<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { errorMessage } from '@/api/http'
import * as metersApi from '@/api/meters'
import { METER_STATUS, type Meter, type MeterReading } from '@/api/meters'
import PowerChart from '@/components/PowerChart.vue'
import { relativeTime, useNow, usePolling } from '@/composables/usePolling'

/** 單一電表的即時資訊：最新讀值、指定區間的功率曲線，每 5 秒更新。 */
const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ meter: Meter | null }>()

const REFRESH_MS = 5000
// 讀值超過這麼久沒更新就提示「資料延遲」（電表每 5 秒送一次）
const STALE_MS = 30_000
const WINDOWS = [
  { label: '30 分鐘', value: 30 * 60_000 },
  { label: '1 小時', value: 60 * 60_000 },
  { label: '6 小時', value: 6 * 60 * 60_000 },
]

const current = ref<Meter | null>(null)
const readings = ref<MeterReading[]>([])
const windowMs = ref(WINDOWS[0]!.value)
const loading = ref(false)
const now = useNow()
// 圖表的時間軸跟著每次更新往前推
const until = ref(Date.now())

const latest = computed(() => current.value?.latest_reading ?? null)
const stale = computed(() => !latest.value || now.value - new Date(latest.value.ts).getTime() > STALE_MS)

/** 開啟或切換區間時整段重新載入。 */
async function loadAll() {
  if (!props.meter) return
  loading.value = true
  try {
    const id = props.meter.id
    const since = new Date(Date.now() - windowMs.value).toISOString()
    const [meter, rows] = await Promise.all([
      metersApi.getMeter(id),
      metersApi.listReadings(id, { since, limit: 5000 }),
    ])
    if (props.meter?.id !== id) return // 載入期間換了電表
    current.value = meter
    readings.value = rows
    until.value = Date.now()
  } catch (e) {
    ElMessage.error(errorMessage(e, '載入讀值失敗'))
  } finally {
    loading.value = false
  }
}

/** 定期更新：只抓最後一筆之後的新讀值，並移除超出區間的舊讀值。 */
async function refresh() {
  if (!props.meter || loading.value) return
  const id = props.meter.id
  const last = readings.value.at(-1)
  const since = last
    ? new Date(new Date(last.ts).getTime() + 1).toISOString()
    : new Date(Date.now() - windowMs.value).toISOString()
  try {
    const [meter, rows] = await Promise.all([
      metersApi.getMeter(id),
      metersApi.listReadings(id, { since, limit: 5000 }),
    ])
    if (props.meter?.id !== id) return
    current.value = meter
    const start = Date.now() - windowMs.value
    readings.value = [...readings.value, ...rows].filter((r) => new Date(r.ts).getTime() >= start)
    until.value = Date.now()
  } catch {
    // 自動更新失敗時不跳錯誤訊息，下一輪再試；畫面上的「資料延遲」會提示
  }
}

watch(
  () => [visible.value, props.meter?.id, windowMs.value] as const,
  ([open]) => {
    if (!open) return
    if (current.value?.id !== props.meter?.id) {
      current.value = props.meter
      readings.value = []
    }
    loadAll()
  },
)

usePolling(refresh, REFRESH_MS, visible)

// ---------- 統計 ----------

const fmt = (v: number | undefined, digits: number) => (v === undefined ? '—' : v.toFixed(digits))
const tiles = computed(() => {
  const r = latest.value ?? undefined
  return [
    { label: '功率', value: fmt(r?.power, 2), unit: 'kW', primary: true },
    { label: '電壓', value: fmt(r?.voltage, 1), unit: 'V' },
    { label: '電流', value: fmt(r?.current, 2), unit: 'A' },
    { label: '功率因數', value: fmt(r?.power_factor, 2), unit: '' },
    { label: '頻率', value: fmt(r?.frequency, 2), unit: 'Hz' },
    { label: '累積度數', value: r ? r.energy_total.toLocaleString('zh-TW', { minimumFractionDigits: 3 }) : '—', unit: 'kWh' },
  ]
})

// 區間用電：最後一筆減第一筆；度數倒退（電表重設）時不顯示
const windowUsage = computed(() => {
  const first = readings.value[0]
  const last = readings.value.at(-1)
  if (!first || !last || first === last) return null
  const used = last.energy_total - first.energy_total
  return used >= 0 ? used : null
})
const windowPeak = computed(() =>
  readings.value.length ? Math.max(...readings.value.map((r) => r.power)) : null,
)
const windowLabel = computed(() => WINDOWS.find((w) => w.value === windowMs.value)?.label ?? '')

const timeFmt = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'short', timeStyle: 'medium' })
</script>

<template>
  <el-drawer v-model="visible" :size="'min(720px, 100vw)'" destroy-on-close>
    <template #header>
      <div v-if="current" class="drawer-title">
        <span class="serial">{{ current.serial_no }}</span>
        <span v-if="current.name" class="muted">{{ current.name }}</span>
        <el-tag :type="METER_STATUS[current.status].type" size="small">{{ METER_STATUS[current.status].label }}</el-tag>
        <el-tag v-if="current.status === 'online' && stale" type="warning" size="small" effect="plain">資料延遲</el-tag>
      </div>
    </template>

    <div v-if="current" v-loading="loading" class="body">
      <div class="meta">
        <span>房間：{{ current.room?.name ?? '未分配' }}</span>
        <span>
          最新讀值：{{ latest ? timeFmt.format(new Date(latest.ts)) : '尚無讀值' }}
          <span v-if="latest" class="muted">（{{ relativeTime(latest.ts, now) }}）</span>
        </span>
      </div>

      <div class="tiles">
        <div v-for="t in tiles" :key="t.label" class="tile" :class="{ primary: t.primary }">
          <div class="tile-label">{{ t.label }}</div>
          <div class="tile-value">
            {{ t.value }}<span v-if="t.unit" class="tile-unit">{{ t.unit }}</span>
          </div>
        </div>
      </div>

      <div class="chart-header">
        <div>
          <div class="chart-title">功率（kW）</div>
          <div class="muted small">
            最近 {{ windowLabel }}：用電
            {{ windowUsage === null ? '—' : `${windowUsage.toFixed(3)} kWh` }}，最高
            {{ windowPeak === null ? '—' : `${windowPeak.toFixed(2)} kW` }}，共 {{ readings.length }} 筆
          </div>
        </div>
        <el-radio-group v-model="windowMs" size="small">
          <el-radio-button v-for="w in WINDOWS" :key="w.value" :value="w.value">{{ w.label }}</el-radio-button>
        </el-radio-group>
      </div>
      <PowerChart :readings="readings" :since="until - windowMs" :until="until" />
      <div class="muted small">每 5 秒自動更新；線段中斷代表該段時間沒有收到讀值。</div>
    </div>
  </el-drawer>
</template>

<style scoped>
.drawer-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  color: var(--el-text-color-primary);
}

.serial {
  font-family: ui-monospace, Consolas, monospace;
  font-weight: 600;
}

.muted {
  color: var(--el-text-color-secondary);
}

.small {
  font-size: 12px;
}

.body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 24px;
  font-size: 13px;
}

.tiles {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.tile {
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.tile-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.tile-value {
  margin-top: 4px;
  font-size: 20px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-primary);
}

.tile.primary .tile-value {
  font-size: 26px;
}

.tile-unit {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.chart-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 8px;
}

.chart-title {
  font-size: 14px;
  font-weight: 600;
}

@media (max-width: 520px) {
  .tiles {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
