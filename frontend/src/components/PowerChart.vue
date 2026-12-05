<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import type { MeterReading } from '@/api/meters'

/**
 * 功率折線圖（單一數列，SVG）：x 軸為時間、y 軸為 kW，滑鼠移上去顯示該時間點的功率。
 * 兩筆讀值相隔超過 gapMs 時斷開線段，看得出電表停機或斷線的空檔。
 */
const props = withDefaults(
  defineProps<{
    readings: MeterReading[]
    since: number // 時間軸起點（ms）
    until: number // 時間軸終點（ms）
    gapMs?: number
    height?: number
  }>(),
  { gapMs: 15_000, height: 220 },
)

const PAD = { top: 12, right: 16, bottom: 28, left: 44 }

// 寬度跟著容器變化，文字才不會被 viewBox 縮放變形
const root = ref<HTMLDivElement>()
const width = ref(600)
let observer: ResizeObserver | undefined
onMounted(() => {
  observer = new ResizeObserver(([entry]) => (width.value = Math.max(240, entry!.contentRect.width)))
  observer.observe(root.value!)
})
onBeforeUnmount(() => observer?.disconnect())

const plotW = computed(() => width.value - PAD.left - PAD.right)
const plotH = computed(() => props.height - PAD.top - PAD.bottom)

const points = computed(() => props.readings.map((r) => ({ t: new Date(r.ts).getTime(), v: r.power, r })))

// y 軸上限取「好讀」的數字：0.5、1、2、2.5、5 × 10^n
function niceMax(v: number): number {
  if (v <= 0) return 1
  const exp = 10 ** Math.floor(Math.log10(v))
  const step = [1, 2, 2.5, 5, 10].find((s) => s * exp >= v)!
  return step * exp
}
const yMax = computed(() => niceMax(Math.max(0, ...points.value.map((p) => p.v)) * 1.1))
const yTicks = computed(() => [0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax.value))

const x = (t: number) => PAD.left + ((t - props.since) / (props.until - props.since)) * plotW.value
const y = (v: number) => PAD.top + plotH.value - (v / yMax.value) * plotH.value

// x 軸刻度：依區間長度選間隔，對齊整點分鐘
const timeFmt = new Intl.DateTimeFormat('zh-TW', { hour: '2-digit', minute: '2-digit', hour12: false })
const xTicks = computed(() => {
  const span = props.until - props.since
  const step = [60_000, 300_000, 600_000, 1_800_000, 3_600_000].find((s) => span / s <= 7) ?? 3_600_000
  const ticks: number[] = []
  for (let t = Math.ceil(props.since / step) * step; t <= props.until; t += step) ticks.push(t)
  return ticks
})

// 依空檔切成多段折線
const paths = computed(() => {
  const segments: string[] = []
  let d = ''
  let prev: number | undefined
  for (const p of points.value) {
    const cmd = prev === undefined || p.t - prev > props.gapMs ? 'M' : 'L'
    if (cmd === 'M' && d) segments.push(d)
    if (cmd === 'M') d = ''
    d += `${cmd}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`
    prev = p.t
  }
  if (d) segments.push(d)
  return segments
})

// ---------- hover：十字線與提示 ----------

const hoverIndex = ref<number | null>(null)
const hovered = computed(() => (hoverIndex.value === null ? null : points.value[hoverIndex.value] ?? null))

function onMove(e: PointerEvent) {
  if (!points.value.length) return
  const rect = (e.currentTarget as SVGElement).getBoundingClientRect()
  const t = props.since + ((e.clientX - rect.left - PAD.left) / plotW.value) * (props.until - props.since)
  // 二分搜尋最接近的讀值
  let lo = 0
  let hi = points.value.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (points.value[mid]!.t < t) lo = mid + 1
    else hi = mid
  }
  const prev = points.value[lo - 1]
  hoverIndex.value = prev && t - prev.t < points.value[lo]!.t - t ? lo - 1 : lo
}

const tooltipTimeFmt = new Intl.DateTimeFormat('zh-TW', {
  hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
})
const tooltipStyle = computed(() => {
  if (!hovered.value) return {}
  const px = x(hovered.value.t)
  // 靠右時提示框改放在左邊，避免超出圖表
  return px > width.value - 160
    ? { right: `${width.value - px + 10}px`, top: `${PAD.top}px` }
    : { left: `${px + 10}px`, top: `${PAD.top}px` }
})
</script>

<template>
  <div ref="root" class="chart">
    <svg
      :width="width"
      :height="height"
      role="img"
      :aria-label="`功率折線圖，共 ${readings.length} 筆讀值`"
      @pointermove="onMove"
      @pointerleave="hoverIndex = null"
    >
      <g class="grid">
        <g v-for="v in yTicks" :key="v">
          <line :x1="PAD.left" :x2="width - PAD.right" :y1="y(v)" :y2="y(v)" />
          <text :x="PAD.left - 6" :y="y(v)" text-anchor="end" dominant-baseline="middle">{{ +v.toFixed(2) }}</text>
        </g>
        <text v-for="t in xTicks" :key="t" :x="x(t)" :y="height - 8" text-anchor="middle">
          {{ timeFmt.format(t) }}
        </text>
      </g>
      <path v-for="(d, i) in paths" :key="i" :d="d" class="line" />
      <g v-if="hovered">
        <line :x1="x(hovered.t)" :x2="x(hovered.t)" :y1="PAD.top" :y2="PAD.top + plotH" class="crosshair" />
        <circle :cx="x(hovered.t)" :cy="y(hovered.v)" r="4" class="dot" />
      </g>
    </svg>
    <div v-if="hovered" class="tooltip" :style="tooltipStyle">
      <div class="tooltip-time">{{ tooltipTimeFmt.format(hovered.t) }}</div>
      <div><b>{{ hovered.v.toFixed(2) }}</b> kW</div>
      <div class="tooltip-sub">{{ hovered.r.voltage.toFixed(1) }} V · {{ hovered.r.current.toFixed(2) }} A</div>
    </div>
    <div v-if="!readings.length" class="empty">這段時間沒有讀值</div>
  </div>
</template>

<style scoped>
.chart {
  position: relative;
  width: 100%;
  user-select: none;
}

svg {
  display: block;
}

.grid line {
  stroke: var(--el-border-color-lighter);
  stroke-width: 1;
}

.grid text {
  font-size: 11px;
  fill: var(--el-text-color-secondary);
  font-variant-numeric: tabular-nums;
}

.line {
  fill: none;
  stroke: var(--el-color-primary);
  stroke-width: 2;
  stroke-linejoin: round;
  stroke-linecap: round;
}

.crosshair {
  stroke: var(--el-text-color-placeholder);
  stroke-width: 1;
  stroke-dasharray: 3 3;
}

.dot {
  fill: var(--el-color-primary);
  stroke: var(--el-bg-color);
  stroke-width: 2;
}

.tooltip {
  position: absolute;
  pointer-events: none;
  padding: 6px 10px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-primary);
  white-space: nowrap;
  background: var(--el-bg-color-overlay);
  border: 1px solid var(--el-border-color-light);
  border-radius: 4px;
  box-shadow: var(--el-box-shadow-light);
  font-variant-numeric: tabular-nums;
}

.tooltip-time,
.tooltip-sub {
  color: var(--el-text-color-secondary);
}

.empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
</style>
