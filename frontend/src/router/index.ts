import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    /** 不需登入即可進入 */
    public?: boolean
    /** 只有 admin 可進入 */
    adminOnly?: boolean
  }
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { title: '登入', public: true },
    },
    {
      path: '/',
      component: () => import('@/layouts/AdminLayout.vue'),
      children: [
        {
          path: '',
          name: 'home',
          component: () => import('@/views/HomeView.vue'),
          meta: { title: '首頁' },
        },
        {
          path: 'rooms',
          name: 'rooms',
          component: () => import('@/views/RoomsView.vue'),
          meta: { title: '房間管理', adminOnly: true },
        },
        {
          path: 'users',
          name: 'users',
          component: () => import('@/views/UsersView.vue'),
          meta: { title: '使用者管理', adminOnly: true },
        },
        {
          path: 'meters',
          name: 'meters',
          component: () => import('@/views/MetersView.vue'),
          meta: { title: '電表管理', adminOnly: true },
        },
        {
          path: 'usage',
          name: 'usage',
          component: () => import('@/views/UsageView.vue'),
          meta: { title: '用電統計', adminOnly: true },
        },
        {
          path: 'occupancies',
          name: 'occupancies',
          component: () => import('@/views/OccupanciesView.vue'),
          meta: { title: '遷入遷出', adminOnly: true },
        },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  if (to.meta.public) {
    // 已登入就不用再看登入頁
    if (to.name === 'login' && auth.isLoggedIn) return { name: 'home' }
    return true
  }

  if (!auth.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  // 重新整理後 store 只剩 token，補抓使用者資料；token 失效時 http 攔截器會導回登入頁
  if (!auth.user) {
    try {
      await auth.loadUser()
    } catch {
      auth.logout()
      return { name: 'login', query: { redirect: to.fullPath } }
    }
  }

  if (to.meta.adminOnly && auth.user?.role !== 'admin') {
    ElMessage.warning('需要管理者權限')
    return { name: 'home' }
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title}｜能源管理後臺` : '能源管理後臺'
})

export default router
