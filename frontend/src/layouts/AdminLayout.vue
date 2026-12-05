<script setup lang="ts">
import { computed, ref, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import {
  ArrowDown,
  Cpu,
  DataAnalysis,
  Expand,
  Fold,
  House,
  HomeFilled,
  Lightning,
  Switch,
  SwitchButton,
  User,
} from '@element-plus/icons-vue'

import { useAuthStore } from '@/stores/auth'

interface MenuItem {
  path: string
  title: string
  icon: Component
  /** 只有 admin 看得到；對應路由的 meta.adminOnly */
  adminOnly?: boolean
}

// 側邊選單；之後新增頁面時加在這裡
const MENU: MenuItem[] = [
  { path: '/', title: '首頁', icon: HomeFilled },
  { path: '/rooms', title: '房間管理', icon: House, adminOnly: true },
  { path: '/occupancies', title: '遷入遷出', icon: Switch, adminOnly: true },
  { path: '/meters', title: '電表管理', icon: Cpu, adminOnly: true },
  { path: '/usage', title: '用電統計', icon: DataAnalysis, adminOnly: true },
  { path: '/users', title: '使用者管理', icon: User, adminOnly: true },
]

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const menu = computed(() => MENU.filter((m) => !m.adminOnly || auth.user?.role === 'admin'))

// 窄螢幕預設收合側邊欄
const collapsed = ref(window.innerWidth < 768)
const roleLabel = computed(() => (auth.user?.role === 'admin' ? '管理者' : '租客'))

async function onLogout() {
  try {
    await ElMessageBox.confirm('確定要登出嗎？', '登出', {
      confirmButtonText: '登出',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  auth.logout()
  router.replace({ name: 'login' })
}
</script>

<template>
  <el-container class="layout">
    <el-aside :width="collapsed ? '64px' : '220px'" class="aside">
      <div class="logo">
        <el-icon :size="22"><Lightning /></el-icon>
        <span v-show="!collapsed">能源管理</span>
      </div>
      <el-menu
        :default-active="route.path"
        :collapse="collapsed"
        :collapse-transition="false"
        router
        background-color="#1d2b3a"
        text-color="#b8c4d0"
        active-text-color="#ffffff"
        class="menu"
      >
        <el-menu-item v-for="item in menu" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="header">
        <div class="header-left">
          <el-button text circle @click="collapsed = !collapsed">
            <el-icon :size="18"><Expand v-if="collapsed" /><Fold v-else /></el-icon>
          </el-button>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item>{{ route.meta.title }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>

        <el-dropdown trigger="click">
          <span class="user">
            <el-avatar :size="30">{{ auth.user?.name.slice(0, 1) }}</el-avatar>
            <span class="user-name">{{ auth.user?.name }}</span>
            <el-icon><ArrowDown /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item disabled>
                {{ auth.user?.email }}（{{ roleLabel }}）
              </el-dropdown-item>
              <el-dropdown-item divided :icon="SwitchButton" @click="onLogout">登出</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>

      <el-main class="main">
        <RouterView />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.layout {
  height: 100%;
}

.aside {
  background-color: #1d2b3a;
  transition: width 0.2s;
  overflow: hidden;
}

.logo {
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #fff;
  font-size: 17px;
  font-weight: 600;
  white-space: nowrap;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.menu {
  border-right: none;
}

.menu .el-menu-item.is-active {
  background-color: var(--el-color-primary);
}

.header {
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-light);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.user {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  outline: none;
}

.user-name {
  font-size: 14px;
}

.main {
  padding: 20px;
}

@media (max-width: 640px) {
  .user-name {
    display: none;
  }
}
</style>
