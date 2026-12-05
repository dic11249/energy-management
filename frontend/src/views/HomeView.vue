<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { ElMessage } from 'element-plus'
import { Cpu, DataLine, House, Lightning, Odometer, User, Warning } from '@element-plus/icons-vue'

import { getDashboard, type Dashboard } from '@/api/dashboard'
import { errorMessage } from '@/api/http'
import { METER_STATUS } from '@/api/meters'
import BarChart, { type Bar } from '@/components/BarChart.vue'
import { relativeTime, useNow, usePolling } from '@/composables/usePolling'
import { useAuthStore } from '@/stores/auth'

interface Stat {
  title: string
  value: string
  unit?: string
  sub: string // 數字下方的補充說明
  icon: Component
  color: string
}

const auth = useAuthStore()
const isAdmin = computed(() => auth.user?.role === 'admin')

const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 12) return '早安'
  if (h < 18) return '午安'
  return '晚安'
})

const today = new Date().toLocaleDateString('zh-TW', {
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  weekday: 'long',
})

// ---------- 資料 ----------

const data = ref<Dashboard | null>(null)
const loading = ref(false)
const now = useNow()

async function load(silent = false) {
  if (!isAdmin.value) return
  if (!silent) loading.value = true
  try {
    data.value = await getDashboard()
  } catch (e) {
    // 自動更新失敗時不跳訊息，下一輪再試
    if (!silent) ElMessage.error(errorMessage(e, '載入儀表板失敗'))
  } finally {
    loading.value = false
  }
}

onMounted(() => load())
// 目前功率每 5 秒會變，但儀表板以趨勢為主，15 秒更新一次就夠
usePolling(() => load(true), 15_000, isAdmin)

// ---------- 統計卡片 ----------

// 數字小時多留一位小數，0.23 度不會被顯示成 0.2
const kwh = (v: number) => v.toLocaleString('zh-TW', { maximumFractionDigits: v < 10 ? 2 : 1 })

const stats = computed<Stat[]>(() => {
  const d = data.value
  if (!d) return []
  return [
    {
      title: '目前總功率', value: d.power_kw.toFixed(2), unit: 'kW', icon: Odometer, color: '#409eff',
      sub: `${d.meters_online} 台在線電表加總`,
    },
    {
      title: '今日用電', value: kwh(d.energy.today), unit: 'kWh', icon: Lightning, color: '#f56c6c',
      sub: `昨日 ${kwh(d.energy.yesterday)} kWh`,
    },
    {
      title: '本月用電', value: kwh(d.energy.this_month), unit: 'kWh', icon: DataLine, color: '#e6a23c',
      sub: `上月 ${kwh(d.energy.last_month)} kWh`,
    },
    {
      title: '房間', value: `${d.rooms_occupied} / ${d.rooms_total}`, icon: House, color: '#409eff',
      sub: `已入住 / 全部，空房 ${d.rooms_total - d.rooms_occupied} 間`,
    },
    {
      title: '租客', value: String(d.tenants_active), unit: '人', icon: User, color: '#67c23a',
      sub: '目前入住中',
    },
    {
      title: '電表', value: `${d.meters_online} / ${d.meters_total}`, icon: Cpu, color: '#67c23a',
      sub: `在線 / 全部，離線 ${d.meters_offline}、未分配 ${d.meters_unassigned}`,
    },
  ]
})

// ---------- 圖表 ----------

const hourFmt = new Intl.DateTimeFormat('zh-TW', { hour: '2-digit', minute: '2-digit', hour12: false })
const hourlyBars = computed<Bar[]>(() =>
  (data.value?.hourly ?? []).map((h) => {
    const start = new Date(h.start)
    const end = new Date(start.getTime() + 3_600_000)
    return { label: `${start.getHours()}`, title: `${hourFmt.format(start)} – ${hourFmt.format(end)}`, value: h.kwh }
  }),
)

const dayFmt = new Intl.DateTimeFormat('zh-TW', { month: 'numeric', day: 'numeric', weekday: 'short' })
const dailyBars = computed<Bar[]>(() =>
  (data.value?.daily ?? []).map((d) => {
    // date 是 YYYY-MM-DD（後端時區的日期），用本地時間解析才不會差一天
    const [y, m, day] = d.date.split('-').map(Number)
    return { label: String(day), title: dayFmt.format(new Date(y!, m! - 1, day)), value: d.kwh }
  }),
)

// ---------- 房間與警示 ----------

const maxRoomKwh = computed(() => Math.max(0, ...(data.value?.room_usage ?? []).map((r) => r.this_month_kwh)))

const ALERT_TEXT = {
  offline: { label: '離線', type: 'danger' },
  stale: { label: '讀值延遲', type: 'warning' },
  no_data: { label: '尚無讀值', type: 'info' },
} as const
</script>

<template>
  <div class="home">
    <el-card shadow="never" class="welcome">
      <div class="welcome-row">
        <div>
          <h2>{{ greeting }}，{{ auth.user?.name }}</h2>
          <p>{{ today }}</p>
        </div>
        <div v-if="data" class="updated">每 15 秒更新 · {{ relativeTime(data.generated_at, now) }}</div>
      </div>
    </el-card>

    <template v-if="isAdmin">
      <div v-if="!data" v-loading="loading" class="loading-box" />

      <template v-else>
        <el-row :gutter="16">
          <el-col v-for="s in stats" :key="s.title" :xs="24" :sm="12" :lg="8" :xl="4">
            <el-card shadow="never" class="stat">
              <div class="stat-icon" :style="{ color: s.color, backgroundColor: `${s.color}1a` }">
                <el-icon :size="22"><component :is="s.icon" /></el-icon>
              </div>
              <div class="stat-body">
                <div class="stat-title">{{ s.title }}</div>
                <div class="stat-value">
                  {{ s.value }}<small v-if="s.unit">{{ s.unit }}</small>
                </div>
                <div class="stat-sub">{{ s.sub }}</div>
              </div>
            </el-card>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :xs="24" :lg="12">
            <el-card shadow="never">
              <template #header>
                <div class="card-header">
                  <span>最近 24 小時用電（kWh）</span>
                  <span class="muted">淡色為目前這個小時</span>
                </div>
              </template>
              <BarChart :bars="hourlyBars" unit="kWh" :digits="3" highlight-last :label-every="3" />
            </el-card>
          </el-col>
          <el-col :xs="24" :lg="12">
            <el-card shadow="never">
              <template #header>
                <div class="card-header">
                  <span>本月每日用電（kWh）</span>
                  <span class="muted">淡色為今天</span>
                </div>
              </template>
              <BarChart
                :bars="dailyBars"
                unit="kWh"
                :digits="2"
                highlight-last
                :label-every="dailyBars.length > 16 ? 2 : 1"
              />
            </el-card>
          </el-col>
        </el-row>

        <el-row :gutter="16">
          <el-col :xs="24" :lg="16">
            <el-card shadow="never">
              <template #header>
                <div class="card-header">
                  <span>各房間本月用電</span>
                  <span class="muted">依用電由多到少</span>
                </div>
              </template>
              <el-table :data="data.room_usage" row-key="room_id" size="small" max-height="360">
                <el-table-column label="房間" prop="room_name" min-width="80" />
                <el-table-column label="租客" min-width="90">
                  <template #default="{ row }">
                    <span v-if="row.tenant_name">{{ row.tenant_name }}</span>
                    <span v-else class="muted">空房</span>
                  </template>
                </el-table-column>
                <el-table-column label="電表" min-width="110">
                  <template #default="{ row }">
                    <span class="serial">{{ row.meter_serial_no }}</span>
                    <el-tag :type="METER_STATUS[row.meter_status as keyof typeof METER_STATUS].type" size="small" class="tag">
                      {{ METER_STATUS[row.meter_status as keyof typeof METER_STATUS].label }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="目前功率" width="100" align="right">
                  <template #default="{ row }">
                    <span class="num">{{ row.power_kw === null ? '—' : `${row.power_kw.toFixed(2)} kW` }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="本月用電" min-width="180">
                  <template #default="{ row }">
                    <div class="usage">
                      <div class="usage-track">
                        <div
                          class="usage-fill"
                          :style="{ width: maxRoomKwh ? `${(row.this_month_kwh / maxRoomKwh) * 100}%` : '0' }"
                        />
                      </div>
                      <span class="num usage-value">{{ kwh(row.this_month_kwh) }} kWh</span>
                    </div>
                  </template>
                </el-table-column>
                <template #empty>
                  <el-empty description="還沒有安裝電表的房間" :image-size="60" />
                </template>
              </el-table>
            </el-card>
          </el-col>
          <el-col :xs="24" :lg="8">
            <el-card shadow="never">
              <template #header>
                <div class="card-header">
                  <span>需要注意的電表</span>
                  <router-link to="/meters" class="link">電表管理</router-link>
                </div>
              </template>
              <ul v-if="data.alerts.length" class="alerts">
                <li v-for="a in data.alerts" :key="a.meter_id">
                  <el-icon class="alert-icon"><Warning /></el-icon>
                  <div class="alert-body">
                    <div>
                      房間 {{ a.room_name }} · <span class="serial">{{ a.serial_no }}</span>
                    </div>
                    <div class="muted small">最後訊息：{{ relativeTime(a.last_seen_at, now) }}</div>
                  </div>
                  <el-tag :type="ALERT_TEXT[a.reason].type" size="small">{{ ALERT_TEXT[a.reason].label }}</el-tag>
                </li>
              </ul>
              <el-empty v-else description="所有已分配的電表都正常回報" :image-size="60" />
            </el-card>
          </el-col>
        </el-row>
      </template>
    </template>
  </div>
</template>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.welcome-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 8px;
}

.welcome h2 {
  margin: 0 0 4px;
  font-size: 20px;
  font-weight: 600;
}

.welcome p {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 14px;
}

.updated,
.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.small {
  font-size: 12px;
}

.loading-box {
  height: 200px;
}

.el-row {
  row-gap: 16px;
}

.stat {
  height: 100%;
}

.stat :deep(.el-card__body) {
  display: flex;
  align-items: center;
  gap: 14px;
}

.stat-icon {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.stat-body {
  min-width: 0;
}

.stat-title {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.stat-value {
  margin-top: 2px;
  font-size: 24px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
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

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.serial {
  font-family: ui-monospace, Consolas, monospace;
}

.tag {
  margin-left: 6px;
}

.num {
  font-variant-numeric: tabular-nums;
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
  min-width: 80px;
  text-align: right;
}

.link {
  font-size: 13px;
  color: var(--el-color-primary);
  text-decoration: none;
}

.alerts {
  margin: 0;
  padding: 0;
  list-style: none;
}

.alerts li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.alerts li:last-child {
  border-bottom: none;
}

.alert-icon {
  color: var(--el-color-warning);
}

.alert-body {
  flex: 1;
  min-width: 0;
  font-size: 13px;
}
</style>
