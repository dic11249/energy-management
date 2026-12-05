<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { niceTicks } from '@/components/chartScale'

/**
 * 長條圖（單一數列，SVG）：每根長條一個區間，滑鼠移上去顯示該區間的數值。
 * highlightLast：最後一根是尚未結束的區間（例如目前這個小時），用較淡的顏色表示。
 * partialIndex：指定哪一根是尚未結束的區間（後面還有尚未到的區間時使用，優先於 highlightLast）。
 */
export interface Bar {
  label: string // x 軸標籤
  title: string // 提示框標題，例如完整日期或時段
  value: number
  pending?: boolean // 尚未到的區間：不畫長條，提示框顯示「尚未到」
}

const props = withDefaults(
  defineProps<{
    bars: Bar[]
    unit: string
    digits?: number
    height?: number
    highlightLast?: boolean
    labelEvery?: number // 每幾根長條顯示一個 x 軸標籤
    partialIndex?: number
  }>(),
  { digits: 2, height: 220, highlightLast: false, labelEvery: 1 },
)

const PAD = { top: 12, right: 8, bottom: 26, left: 44 }

const partial = computed(() => props.partialIndex ?? (props.highlightLast ? props.bars.length - 1 : -1))
const GAP = 2 // 長條之間的間距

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

const yTicks = computed(() => niceTicks(Math.max(0, ...props.bars.map((b) => b.value)) * 1.05))
const yMax = computed(() => yTicks.value.at(-1)!)
const y = (v: number) => PAD.top + plotH.value - (v / yMax.value) * plotH.value

const slot = computed(() => plotW.value / Math.max(1, props.bars.length))
const barW = computed(() => Math.max(1, Math.min(40, slot.value - GAP)))
const barX = (i: number) => PAD.left + i * slot.value + (slot.value - barW.value) / 2

/** 上方圓角 4px、底部貼齊基線的長條路徑。 */
function barPath(i: number, v: number): string {
  const x0 = barX(i)
  const w = barW.value
  const top = y(v)
  const base = y(0)
  const r = Math.min(4, w / 2, base - top)
  if (base - top < 0.5) return ''
  return `M${x0},${base} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + w - r} Q${x0 + w},${top} ${x0 + w},${top + r} V${base} Z`
}

const hoverIndex = ref<number | null>(null)
const hovered = computed(() => (hoverIndex.value === null ? null : props.bars[hoverIndex.value] ?? null))

function onMove(e: PointerEvent) {
  const rect = (e.currentTarget as SVGElement).getBoundingClientRect()
  const i = Math.floor((e.clientX - rect.left - PAD.left) / slot.value)
  hoverIndex.value = i >= 0 && i < props.bars.length ? i : null
}

const tooltipStyle = computed(() => {
  if (hoverIndex.value === null) return {}
  const cx = barX(hoverIndex.value) + barW.value / 2
  return cx > width.value - 150
    ? { right: `${width.value - cx + 10}px`, top: `${PAD.top}px` }
    : { left: `${cx + 10}px`, top: `${PAD.top}px` }
})
</script>

<template>
  <div ref="root" class="chart">
    <svg
      :width="width"
      :height="height"
      role="img"
      :aria-label="`長條圖，共 ${bars.length} 個區間，單位 ${unit}`"
      @pointermove="onMove"
      @pointerleave="hoverIndex = null"
    >
      <g class="grid">
        <g v-for="v in yTicks" :key="v">
          <line :x1="PAD.left" :x2="width - PAD.right" :y1="y(v)" :y2="y(v)" />
          <text :x="PAD.left - 6" :y="y(v)" text-anchor="end" dominant-baseline="middle">{{ v }}</text>
        </g>
      </g>
      <!-- 滑鼠所在區間的底色，比長條本身好瞄準 -->
      <rect
        v-if="hoverIndex !== null"
        :x="PAD.left + hoverIndex * slot"
        :y="PAD.top"
        :width="slot"
        :height="plotH"
        class="hover-band"
      />
      <path
        v-for="(b, i) in bars"
        :key="i"
        :d="barPath(i, b.value)"
        class="bar"
        :class="{ partial: i === partial }"
      />
      <g class="grid">
        <template v-for="(b, i) in bars" :key="i">
          <text v-if="i % labelEvery === 0" :x="barX(i) + barW / 2" :y="height - 8" text-anchor="middle">
            {{ b.label }}
          </text>
        </template>
      </g>
    </svg>
    <div v-if="hovered" class="tooltip" :style="tooltipStyle">
      <div class="tooltip-title">{{ hovered.title }}</div>
      <div v-if="hovered.pending" class="tooltip-title">尚未到</div>
      <div v-else>
        <b>{{ hovered.value.toFixed(digits) }}</b> {{ unit }}
        <span v-if="hoverIndex === partial" class="tooltip-title">（進行中）</span>
      </div>
    </div>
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
}

.grid text {
  font-size: 11px;
  fill: var(--el-text-color-secondary);
  font-variant-numeric: tabular-nums;
}

.bar {
  fill: var(--el-color-primary);
}

.bar.partial {
  fill: var(--el-color-primary-light-5);
}

.hover-band {
  fill: var(--el-fill-color-light);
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

.tooltip-title {
  color: var(--el-text-color-secondary);
}
</style>
