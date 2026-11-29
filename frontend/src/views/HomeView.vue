<script setup lang="ts">
import { computed, type Component } from 'vue'
import { Cpu, House, Lightning, User } from '@element-plus/icons-vue'

import { useAuthStore } from '@/stores/auth'

interface Stat {
  title: string
  value: string
  unit?: string
  icon: Component
  color: string
}

const auth = useAuthStore()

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

// 後端尚未提供統計 API，先以「—」佔位；之後接上 API 後替換 value
const stats: Stat[] = [
  { title: '房間數', value: '—', icon: House, color: '#409eff' },
  { title: '電表數', value: '—', icon: Cpu, color: '#67c23a' },
  { title: '租客數', value: '—', icon: User, color: '#e6a23c' },
  { title: '本月用電', value: '—', unit: 'kWh', icon: Lightning, color: '#f56c6c' },
]
</script>

<template>
  <div class="home">
    <el-card shadow="never" class="welcome">
      <h2>{{ greeting }}，{{ auth.user?.name }}</h2>
      <p>{{ today }}</p>
    </el-card>

    <el-row :gutter="16">
      <el-col v-for="s in stats" :key="s.title" :xs="24" :sm="12" :lg="6">
        <el-card shadow="hover" class="stat">
          <div class="stat-icon" :style="{ color: s.color, backgroundColor: `${s.color}1a` }">
            <el-icon :size="24"><component :is="s.icon" /></el-icon>
          </div>
          <div>
            <div class="stat-title">{{ s.title }}</div>
            <div class="stat-value">
              {{ s.value }}<small v-if="s.unit">{{ s.unit }}</small>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="placeholder">
      <template #header>用電趨勢</template>
      <el-empty description="尚無資料，待電表資料收集服務上線後顯示" :image-size="100" />
    </el-card>
  </div>
</template>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 16px;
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

.el-row {
  row-gap: 16px;
}

.stat :deep(.el-card__body) {
  display: flex;
  align-items: center;
  gap: 16px;
}

.stat-icon {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.stat-title {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
}

.stat-value small {
  margin-left: 4px;
  font-size: 13px;
  font-weight: normal;
  color: var(--el-text-color-secondary);
}
</style>
