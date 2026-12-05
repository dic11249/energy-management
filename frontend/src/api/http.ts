import axios, { AxiosError } from 'axios'

// router、auth store 與此檔互相引用，但只在攔截器回呼中使用，執行時都已初始化完成
import router from '@/router'
import { useAuthStore } from '@/stores/auth'

export const TOKEN_KEY = 'access_token'

/** 後端統一回應格式（見 backend/app/core/response.py）。 */
export interface ApiResponse<T> {
  success: boolean
  message: string
  data: T | null
  errors: { field: string | null; message: string }[] | null
}

export const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

// 每個請求自動帶上 Bearer token
http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// token 失效時清除並導回登入頁；登入 API 本身的 401 交給呼叫端顯示錯誤
http.interceptors.response.use(
  (res) => res,
  (error: AxiosError) => {
    if (error.response?.status === 401 && !error.config?.url?.startsWith('/auth/token')) {
      // 透過 store 清除，guard 才不會以為還在登入狀態
      useAuthStore().logout()
      const current = router.currentRoute.value
      // 租客專區導回租客登入頁，後臺導回後臺登入頁
      const loginName = current.meta.portal ? 'portal-login' : 'login'
      if (current.name !== loginName) {
        router.replace({ name: loginName, query: { redirect: current.fullPath } })
      }
    }
    return Promise.reject(error)
  },
)

/** 從錯誤中取出給使用者看的訊息。 */
export function errorMessage(error: unknown, fallback = '發生錯誤，請稍後再試'): string {
  if (axios.isAxiosError(error)) {
    const body = error.response?.data as Partial<ApiResponse<unknown>> | undefined
    if (body?.message) return body.message
    if (!error.response) return '無法連線到伺服器'
  }
  return fallback
}
