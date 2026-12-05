<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { DataAnalysis, House, Odometer, SwitchButton, TrendCharts } from '@element-plus/icons-vue'

import { errorMessage } from '@/api/http'
import { METER_STATUS } from '@/api/meters'
import { getMyRoom, type TenantRoom } from '@/api/tenant'
import BarChart, { type Bar } from '@/components/BarChart.vue'
import { relativeTime, useNow, usePolling } from '@/composables/usePolling'
import { useAuthStore } from '@/stores/auth'

// 讀值超過這麼久沒更新就標示「資料延遲」（電表每 5 秒回報一次）
const STALE_MS = 30_000

const auth = useAuthStore()
const router = useRouter()
const now = useNow()

const data = ref<TenantRoom | null>(null)
const loading = ref(true)
const error = ref('')

async function load() {
  try {
    data.value = await getMyRoom()
    error.value = ''
  } catch (e) {
    error.value = errorMessage(e, '載入失敗')
  } finally {
    loading.value = false
  }
}

onMounted(load)
usePolling(load, 10_000)

const room = computed(() => data.value?.room ?? null)
const meter = computed(() => data.value?.meter ?? null)
const reading = computed(() => meter.value?.latest_reading ?? null)
const usage = computed(() => data.value?.usage ?? null)

const stale = computed(
  () => meter.value?.status === 'online' && (!reading.value || now.value - new Date(reading.value.ts).getTime() > STALE_MS),
)

const daysLived = computed(() => {
  if (!data.value?.move_in_at) return 0
  return Math.max(1, Math.ceil((now.value - new Date(data.value.move_in_at).getTime()) / 86_400_000))
})

const monthLabel = computed(() => {
  if (!usage.value) return ''
  const d = new Date(usage.value.month_start)
  return `${d.getMonth() + 1} 月`
})

// 今天 24 小時的長條：已過的時段用後端資料，之後的時段標示尚未到
const todayHourly = computed(() => usage.value?.today_hourly ?? [])
const hourlyBars = computed<Bar[]>(() =>
  Array.from({ length: 24 }, (_, h) => {
    const item = todayHourly.value[h]
    return {
      label: String(h),
      title: `${String(h).padStart(2, '0')}:00 – ${String(h + 1).padStart(2, '0')}:00`,
      value: item?.kwh ?? 0,
      pending: !item,
    }
  }),
)
const todayKwh = computed(() => todayHourly.value.reduce((sum, h) => sum + h.kwh, 0))

const kwh = (v: number) => v.toLocaleString('zh-TW', { maximumFractionDigits: v < 10 ? 2 : 1 })
// 金額：小額保留一位小數，避免 1.4 元顯示成 1 元
const ntd = (v: number) => v.toLocaleString('zh-TW', { maximumFractionDigits: v < 100 ? 1 : 0 })
const date = (v: string) => new Date(v).toLocaleDateString('zh-TW', { year: 'numeric', month: '2-digit', day: '2-digit' })

async function logout() {
  const ok = await ElMessageBox.confirm('確定要登出嗎？', '登出', { type: 'warning' }).catch(() => false)
  if (!ok) return
  auth.logout()
  router.replace({ name: 'portal-login' })
}
</script>

<template>
  <div class="portal">
    <header class="portal-header">
      <div class="title">
        <el-icon :size="20"><House /></el-icon>
        <span>租客專區</span>
      </div>
      <div class="user">
        <span class="name">{{ auth.user?.name }}</span>
        <el-button :icon="SwitchButton" text @click="logout">登出</el-button>
      </div>
    </header>

    <main class="portal-main" v-loading="loading && !data">
      <el-alert v-if="error && !data" :title="error" type="error" show-icon :closable="false" />

      <el-empty v-else-if="data && !room" description="目前沒有入住中的房間，請聯絡管理者" />

      <div v-else-if="room" class="cards">
        <!-- 電表資訊 -->
        <el-card class="card" shadow="hover">
          <template #header>
            <div class="card-header">
              <span><el-icon><Odometer /></el-icon> 電表資訊</span>
              <div v-if="meter" class="tags">
                <el-tag v-if="stale" type="warning" size="small" effect="plain">資料延遲</el-tag>
                <el-tag :type="METER_STATUS[meter.status].type" size="small">{{ METER_STATUS[meter.status].label }}</el-tag>
              </div>
            </div>
          </template>

          <el-empty v-if="!meter" description="房間尚未安裝電表" :image-size="60" />
          <template v-else>
            <div class="hero">
              <div class="hero-label">目前功率</div>
              <div class="hero-value">
                {{ reading && meter.status === 'online' ? reading.power.toFixed(3) : '—' }}<small>kW</small>
              </div>
            </div>
            <dl class="grid">
              <div><dt>電壓</dt><dd>{{ reading ? `${reading.voltage.toFixed(1)} V` : '—' }}</dd></div>
              <div><dt>電流</dt><dd>{{ reading ? `${reading.current.toFixed(2)} A` : '—' }}</dd></div>
              <div><dt>功率因數</dt><dd>{{ reading ? reading.power_factor.toFixed(2) : '—' }}</dd></div>
              <div><dt>頻率</dt><dd>{{ reading ? `${reading.frequency.toFixed(1)} Hz` : '—' }}</dd></div>
              <div><dt>電表度數</dt><dd>{{ reading ? `${kwh(reading.energy_total)} 度` : '—' }}</dd></div>
              <div><dt>序號</dt><dd>{{ meter.serial_no }}</dd></div>
            </dl>
            <div class="foot">更新於 {{ relativeTime(reading?.ts ?? meter.last_seen_at, now) }}</div>
          </template>
        </el-card>

        <!-- 房間資訊 -->
        <el-card class="card" shadow="hover">
          <template #header>
            <div class="card-header">
              <span><el-icon><House /></el-icon> 房間資訊</span>
            </div>
          </template>
          <div class="hero">
            <div class="hero-label">房間</div>
            <div class="hero-value">{{ room.name }}</div>
          </div>
          <dl class="grid">
            <div><dt>月租金</dt><dd>NT$ {{ ntd(room.monthly_rent) }}</dd></div>
            <div><dt>入住日期</dt><dd>{{ data?.move_in_at ? date(data.move_in_at) : '—' }}</dd></div>
            <div><dt>已入住</dt><dd>{{ daysLived }} 天</dd></div>
          </dl>
          <p v-if="room.description" class="desc">{{ room.description }}</p>
        </el-card>

        <!-- 資料統計 -->
        <el-card class="card" shadow="hover">
          <template #header>
            <div class="card-header">
              <span><el-icon><DataAnalysis /></el-icon> 資料統計</span>
            </div>
          </template>

          <el-empty v-if="!usage" description="尚無用電資料" :image-size="60" />
          <template v-else>
            <div class="stats">
              <div class="stat">
                <div class="hero-label">累積用電</div>
                <div class="hero-value">{{ kwh(usage.total_kwh) }}<small>度</small></div>
                <div class="sub">自 {{ data?.move_in_at ? date(data.move_in_at) : '' }} 入住起</div>
              </div>
              <div class="stat">
                <div class="hero-label">{{ monthLabel }}預估電費</div>
                <template v-if="usage.projected_month_cost != null && usage.projected_month_kwh != null">
                  <div class="hero-value cost"><small>NT$</small>{{ ntd(usage.projected_month_cost) }}</div>
                  <div class="sub">預估 {{ kwh(usage.projected_month_kwh) }} 度</div>
                </template>
                <template v-else>
                  <div class="hero-value pending">計算中</div>
                  <div class="sub">月初或入住 1 小時後開始推估</div>
                </template>
              </div>
            </div>
            <dl class="grid">
              <div><dt>本月至今用電</dt><dd>{{ kwh(usage.this_month_kwh) }} 度</dd></div>
              <div><dt>本月至今電費</dt><dd>NT$ {{ ntd(usage.this_month_cost) }}</dd></div>
            </dl>
            <div class="foot">
              電費以每度 {{ usage.rate }} 元計算；預估值依本月至今的平均用電推算到月底，僅供參考
            </div>
          </template>
        </el-card>

        <!-- 今日每小時用電 -->
        <el-card v-if="usage" class="card wide" shadow="hover">
          <template #header>
            <div class="card-header">
              <span><el-icon><TrendCharts /></el-icon> 今日每小時用電</span>
              <span class="muted">合計 {{ kwh(todayKwh) }} 度・約 NT$ {{ ntd(todayKwh * usage.rate) }}</span>
            </div>
          </template>
          <BarChart
            :bars="hourlyBars"
            unit="度"
            :digits="3"
            :partial-index="todayHourly.length - 1"
            :label-every="3"
          />
          <div class="foot">淡色為目前這個小時（尚未結束）；入住前的時段不計</div>
        </el-card>
      </div>
    </main>
  </div>
</template>

<style scoped>
.portal {
  min-height: 100%;
  background: #f3f7f5;
}

.portal-header {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
  padding: 0 16px;
  background: #fff;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 17px;
  font-weight: 600;
  color: var(--el-color-success);
}

.user {
  display: flex;
  align-items: center;
  gap: 4px;
}

.user .name {
  font-size: 14px;
  color: var(--el-text-color-regular);
}

.portal-main {
  max-width: 1100px;
  min-height: 240px;
  margin: 0 auto;
  padding: 16px;
}

.cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

/* 三張卡片同高：卡片內容撐滿，說明文字貼齊底部 */
.card {
  display: flex;
  flex-direction: column;
  border-radius: 12px;
}

.card :deep(.el-card__body) {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.card.wide {
  grid-column: 1 / -1;
}

@media (max-width: 900px) {
  .cards {
    grid-template-columns: minmax(0, 1fr);
  }
}

.muted {
  font-size: 13px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 12px;
  font-weight: 600;
}

.card-header span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.tags {
  display: flex;
  gap: 6px;
}

.hero-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.hero-value {
  margin-top: 4px;
  font-size: 30px;
  font-weight: 600;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}

.hero-value small {
  margin: 0 4px;
  font-size: 14px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.hero-value.cost {
  color: var(--el-color-success);
}

.hero-value.pending {
  font-size: 20px;
  line-height: 36px;
  color: var(--el-text-color-secondary);
}

.hero-value.cost small {
  margin-left: 0;
}

.stats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.sub {
  margin-top: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px 16px;
  margin: 16px 0 0;
  padding-top: 14px;
  border-top: 1px dashed var(--el-border-color);
}

.grid dt {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.grid dd {
  margin: 2px 0 0;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.desc {
  margin: 14px 0 0;
  font-size: 13px;
  color: var(--el-text-color-regular);
  white-space: pre-line;
}

.foot {
  margin-top: auto;
  padding-top: 14px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
