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
    /** 租客專區（只有 member 可進入，未登入時導到租客登入頁） */
    portal?: boolean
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
      path: '/portal/login',
      name: 'portal-login',
      component: () => import('@/views/portal/PortalLoginView.vue'),
      meta: { title: '租客登入', public: true, portal: true },
    },
    {
      path: '/portal',
      name: 'portal',
      component: () => import('@/views/portal/PortalView.vue'),
      meta: { title: '我的房間', portal: true },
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

/** 登入後的首頁：管理者到後臺，租客到租客專區。 */
const homeOf = (role: 'admin' | 'member') => ({ name: role === 'admin' ? 'home' : 'portal' })

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  const loginName = to.meta.portal ? 'portal-login' : 'login'

  // 重新整理後 store 只剩 token，補抓使用者資料；token 失效時清除，當作未登入
  if (auth.isLoggedIn && !auth.user) {
    try {
      await auth.loadUser()
    } catch {
      auth.logout()
    }
  }

  if (to.meta.public) {
    // 已登入就不用再看登入頁
    return auth.user ? homeOf(auth.user.role) : true
  }

  if (!auth.user) {
    return { name: loginName, query: { redirect: to.fullPath } }
  }

  // 租客只能使用租客專區；管理者使用後臺
  if (to.meta.portal && auth.user.role !== 'member') {
    ElMessage.warning('租客專區僅供租客使用')
    return { name: 'home' }
  }
  if (!to.meta.portal && auth.user.role !== 'admin') {
    return { name: 'portal' }
  }
  if (to.meta.adminOnly && auth.user.role !== 'admin') {
    ElMessage.warning('需要管理者權限')
    return { name: 'home' }
  }
  return true
})

router.afterEach((to) => {
  const site = to.meta.portal ? '租客專區' : '能源管理後臺'
  document.title = to.meta.title ? `${to.meta.title}｜${site}` : site
})

export default router
