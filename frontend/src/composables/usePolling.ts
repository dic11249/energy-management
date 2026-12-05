import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'

/**
 * 定期執行 task（例如重新載入即時資料）。
 *
 * - 上一次執行完成後才排下一次，請求變慢時不會疊在一起
 * - 分頁切到背景時暫停，切回來立即執行一次
 * - enabled 為 false 時停止；元件卸載時自動停止
 */
export function usePolling(task: () => Promise<unknown>, intervalMs: number, enabled: Ref<boolean> = ref(true)) {
  let timer: ReturnType<typeof setTimeout> | undefined
  let running = false
  let stopped = false

  function schedule() {
    clearTimeout(timer)
    if (!stopped && enabled.value && !document.hidden) timer = setTimeout(tick, intervalMs)
  }

  async function tick() {
    if (running) return
    running = true
    try {
      await task()
    } finally {
      running = false
      schedule()
    }
  }

  function onVisibility() {
    if (document.hidden) clearTimeout(timer)
    else if (enabled.value) tick()
  }

  watch(enabled, (on) => (on ? tick() : clearTimeout(timer)))
  onMounted(() => {
    document.addEventListener('visibilitychange', onVisibility)
    schedule()
  })
  onBeforeUnmount(() => {
    stopped = true
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', onVisibility)
  })
}

/** 每秒更新的目前時間，用來顯示「3 秒前」這類相對時間。 */
export function useNow(intervalMs = 1000) {
  const now = ref(Date.now())
  let timer: ReturnType<typeof setInterval> | undefined
  onMounted(() => (timer = setInterval(() => (now.value = Date.now()), intervalMs)))
  onBeforeUnmount(() => clearInterval(timer))
  return now
}

/** 相對時間：剛剛、12 秒前、3 分鐘前、2 小時前、5 天前。 */
export function relativeTime(value: string | null | undefined, now: number): string {
  if (!value) return '—'
  const sec = Math.max(0, Math.round((now - new Date(value).getTime()) / 1000))
  if (sec < 5) return '剛剛'
  if (sec < 60) return `${sec} 秒前`
  if (sec < 3600) return `${Math.floor(sec / 60)} 分鐘前`
  if (sec < 86400) return `${Math.floor(sec / 3600)} 小時前`
  return `${Math.floor(sec / 86400)} 天前`
}
