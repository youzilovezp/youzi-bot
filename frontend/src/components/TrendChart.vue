<template>
  <!-- 累积完成趋势图：度量页与看板「统计」视图共用。
       统一单 Y 轴（柱与折线同一根刻度尺，不画双轴误导高低比较），
       带 Y 轴刻度值、横向网格线、X 轴日期（30 天时抽稀防重叠）、
       图例与每个点的 title 悬浮数值。

       2026-12-29 加上入场：折线沿路径描绘、柱从基线生长、区域渐变填充。
       三者都只在**首次渲染**播一次（`played` 记在组件实例上），
       换数据（切 7/14/30 日）不重播 —— 重播会让「数据变了」看起来像「页面闪了」。
       reduced-motion 下直接落终态（见 script 的 played 初始值）。 -->
  <div class="trend-wrap">
    <svg
      :class="[svgClass, { 'is-drawn': played }]"
      :viewBox="`0 0 ${W} ${H}`"
      role="img"
      :aria-label="`${days} 天累积完成趋势图：区间内完成 ${sumClosed} 条，累计完成 ${lastCumulative} 条`"
    >
      <defs>
        <!-- 区域渐变：只改 fill-opacity，颜色取 --pm-accent（不写色值字面量） -->
        <linearGradient id="trend-area-grad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="var(--pm-accent)" stop-opacity="0.22" />
          <stop offset="1" stop-color="var(--pm-accent)" stop-opacity="0" />
        </linearGradient>
      </defs>

      <!-- Y 轴网格线与刻度值 -->
      <g v-for="(g, i) in ticks" :key="`g${i}`">
        <line :x1="PAD_L" :x2="W - PAD_R" :y1="g.y" :y2="g.y" class="trend-grid" />
        <text :x="PAD_L - 6" :y="g.y + 3" text-anchor="end" class="trend-y-label">{{ g.value }}</text>
      </g>

      <!-- 累积完成面积（渐变填充）：给折线一个「量」的体量感，不改读数 -->
      <polygon v-if="areaPoints" :points="areaPoints" fill="url(#trend-area-grad)" class="trend-area" />

      <!-- 当天完成柱（圆角、实色浅蓝填充） -->
      <rect
        v-for="(p, i) in points"
        v-show="p.barH > 0"
        :key="`b${i}`"
        :x="p.x - barW / 2"
        :y="p.barY"
        :width="barW"
        :height="p.barH"
        rx="2"
        class="trend-bar"
        :style="{ '--bar-delay': `${Math.min(i * 14, 120)}ms` }"
      >
        <title>{{ p.fullDate }}：当天完成 {{ p.closed }} 条，累积完成 {{ p.cumulative }} 条</title>
      </rect>

      <!-- 累积完成折线与数据点 -->
      <polyline :points="linePoints" class="trend-line" pathLength="1" />
      <g v-for="(p, i) in points" :key="`c${i}`">
        <circle
          :cx="p.x"
          :cy="p.y"
          :r="hoverIndex === i ? 4 : 2.8"
          class="trend-dot"
          :class="{ 'trend-dot--on': hoverIndex === i }"
        />
        <rect
          :x="p.x - hitW / 2"
          :y="PAD_T"
          :width="hitW"
          :height="plotH"
          fill="transparent"
          @mouseenter="hoverIndex = i"
          @mouseleave="hoverIndex = -1"
        >
          <title>{{ p.fullDate }}：当天完成 {{ p.closed }} 条，累积完成 {{ p.cumulative }} 条</title>
        </rect>
      </g>

      <!-- 当前悬停点的数值提示（不用浏览器原生 tooltip 才有即时反馈） -->
      <g v-if="hovered" class="trend-tooltip" pointer-events="none">
        <rect
          :x="tooltipBox.x"
          :y="tooltipBox.y"
          :width="tooltipBox.w"
          :height="30"
          rx="4"
          class="trend-tooltip-bg"
        />
        <text :x="tooltipBox.x + tooltipBox.w / 2" :y="tooltipBox.y + 19" text-anchor="middle" class="trend-tooltip-text">
          {{ hovered.short }} · 当日 +{{ hovered.closed }} · 累积 {{ hovered.cumulative }}
        </text>
      </g>
    </svg>

    <div class="trend-axis" :style="{ paddingLeft: `${PAD_L}px`, paddingRight: `${PAD_R}px` }">
      <span
        v-for="(p, i) in points"
        :key="`a${i}`"
        class="trend-tick tabular-nums"
        :class="{ 'trend-tick--on': showTick(i) }"
      >
        {{ showTick(i) ? p.short : '' }}
      </span>
    </div>

    <div class="trend-legend">
      <span class="trend-legend-item">
        <i class="trend-swatch trend-swatch--line" aria-hidden="true"></i>
        累积已完成：<b class="tabular-nums">{{ lastCumulative }}</b>
      </span>
      <span class="trend-legend-item">
        <i class="trend-swatch trend-swatch--bar" aria-hidden="true"></i>
        区间内完成：<b class="tabular-nums">{{ sumClosed }}</b>
      </span>
      <span class="trend-legend-item">
        区间内新增：<b class="tabular-nums">{{ sumCreated }}</b>
      </span>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { prefersReducedMotion } from '../composables/useReducedMotion.js'

const props = defineProps({
  trend: { type: Array, default: () => [] },
  days: { type: Number, default: 7 },
  svgClass: { type: String, default: 'chart' },
})

const W = 720
const H = 200
const PAD_L = 30
const PAD_R = 16
const PAD_T = 14
const PAD_B = 10
const plotH = H - PAD_T - PAD_B
const plotW = W - PAD_L - PAD_R

const barW = computed(() => Math.min(18, Math.max(6, (plotW / Math.max(1, props.trend.length)) * 0.45)))
const hitW = computed(() => Math.max(12, plotW / Math.max(1, props.trend.length)))

const sumCreated = computed(() => props.trend.reduce((a, p) => a + (p.created || 0), 0))
const sumClosed = computed(() => props.trend.reduce((a, p) => a + (p.closed || 0), 0))
const lastCumulative = computed(() =>
  props.trend.length ? props.trend[props.trend.length - 1].cumulative_closed : 0
)

/** 刻度上限取好看的整数（1/2/5 × 10^n），柱和折线共用同一根轴 */
const yMax = computed(() => {
  const raw = Math.max(1, ...props.trend.map((p) => p.cumulative_closed || 0), ...props.trend.map((p) => p.closed || 0))
  if (raw <= 5) return Math.max(1, Math.ceil(raw))
  const mag = 10 ** Math.floor(Math.log10(raw))
  const norm = raw / mag
  const nice = norm <= 1.2 ? 1.2 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10
  return nice * mag
})

const ticks = computed(() => {
  const n = 3
  const out = []
  for (let i = 0; i <= n; i += 1) {
    const value = Math.round((yMax.value * i) / n)
    out.push({ y: PAD_T + plotH - (value / yMax.value) * plotH, value })
  }
  return out
})

const points = computed(() => {
  const n = props.trend.length
  const step = n > 1 ? plotW / (n - 1) : 0
  return props.trend.map((p, i) => {
    const x = n > 1 ? PAD_L + step * i : PAD_L + plotW / 2
    const baseY = PAD_T + plotH
    const barH = Math.max(p.closed > 0 ? 2 : 0, (p.closed / yMax.value) * plotH)
    return {
      x,
      y: baseY - ((p.cumulative_closed || 0) / yMax.value) * plotH,
      barY: baseY - barH,
      barH,
      short: String(p.date || '').slice(5),
      fullDate: p.date || '',
      closed: p.closed || 0,
      created: p.created || 0,
      cumulative: p.cumulative_closed || 0,
    }
  })
})

const linePoints = computed(() => points.value.map((p) => `${p.x},${p.y}`).join(' '))

/** 面积多边形：折线 + 基线闭合。少于 2 个点不画（退化成一个点没有面积）。 */
const areaPoints = computed(() => {
  if (points.value.length < 2) return ''
  const baseY = PAD_T + plotH
  const first = points.value[0]
  const last = points.value[points.value.length - 1]
  return `${linePoints.value} ${last.x},${baseY} ${first.x},${baseY}`
})

/** 日期抽稀：7 天全标；14 天隔一个；30 天隔 4 个并保证首尾都在 */
function showTick(i) {
  const n = points.value.length
  if (n <= 7) return true
  if (i === 0 || i === n - 1) return true
  const every = n <= 16 ? 2 : 5
  return i % every === 0
}

const hoverIndex = ref(-1)
const hovered = computed(() => points.value[hoverIndex.value] || null)
const tooltipBox = computed(() => {
  const p = hovered.value
  if (!p) return { x: 0, y: 0, w: 0 }
  const w = 196
  const x = Math.min(W - PAD_R - w, Math.max(PAD_L, p.x - w / 2))
  const y = Math.max(2, p.y - 40)
  return { x, y, w }
})

/**
 * 入场只播一次。
 *
 * reduced-motion 时初始就是 true —— CSS 里 `.is-drawn` 是终态，
 * 于是「不播」等于「直接画完」，不需要在 JS 里另写一套终态。
 */
const played = ref(prefersReducedMotion())
onMounted(() => {
  if (played.value) return
  // 等一帧再挂 class：否则组件挂载与 class 生效在同一帧，浏览器看不到起始态，
  // 过渡会被吞掉（等于没播）。
  requestAnimationFrame(() => {
    played.value = true
  })
})
</script>

<style scoped>
.trend-wrap {
  padding-top: var(--pm-gap-8);
  min-width: 0;
}
.chart,
.bl-trend {
  width: 100%;
  height: auto;
  aspect-ratio: 720 / 200;
  max-height: 230px;
  display: block;
  overflow: visible;
}
.trend-grid {
  stroke: var(--pm-line);
  stroke-width: 1;
}
.trend-y-label {
  font-size: var(--pm-text-micro);
  fill: var(--pm-ink-ghost);
  font-variant-numeric: tabular-nums;
}
.trend-bar {
  fill: var(--pm-accent-soft);
  stroke: var(--pm-accent);
  stroke-opacity: 0.35;
  stroke-width: 1;
  /* 柱从基线长出来：transform-origin 在柱底，scaleY 0 → 1 */
  transform-box: fill-box;
  transform-origin: bottom;
  transform: scaleY(0);
  transition: transform 420ms var(--pm-ease) var(--bar-delay, 0ms);
}
.is-drawn .trend-bar {
  transform: scaleY(1);
}
.trend-area {
  opacity: 0;
  transition: opacity 520ms var(--pm-ease) 120ms;
}
.is-drawn .trend-area {
  opacity: 1;
}
.trend-line {
  fill: none;
  stroke: var(--pm-accent);
  stroke-width: 2;
  stroke-linejoin: round;
  stroke-linecap: round;
  /* pathLength=1 把路径归一化成 1，dasharray 就能直接写 1 / 1 */
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  transition: stroke-dashoffset 640ms var(--pm-ease);
}
.is-drawn .trend-line {
  stroke-dashoffset: 0;
}
.trend-dot {
  fill: var(--pm-ground);
  stroke: var(--pm-accent);
  stroke-width: 2;
  transition: r var(--pm-dur-fast) var(--pm-ease),
    stroke-width var(--pm-dur-fast) var(--pm-ease);
}
/* 悬停点：一圈强调色的光环，让人一眼找到「当前读的是哪个点」 */
.trend-dot--on {
  stroke-width: 3;
}
.trend-tooltip-bg {
  fill: var(--pm-ground);
  stroke: var(--pm-line-strong);
  filter: drop-shadow(0 2px 4px var(--pm-overlay));
}
.trend-tooltip-text {
  font-size: var(--pm-text-micro);
  fill: var(--pm-ink);
  font-variant-numeric: tabular-nums;
}
.trend-axis {
  display: flex;
  justify-content: space-between;
  margin-top: var(--pm-gap-4);
}
.trend-tick {
  flex: 1;
  text-align: center;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  white-space: nowrap;
}
.trend-tick:first-child { text-align: left; }
.trend-tick:last-child { text-align: right; }
.trend-legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--pm-gap-8) var(--pm-gap-16);
  margin-top: var(--pm-gap-10);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.trend-legend b { color: var(--pm-ink); }
.trend-legend-item { display: inline-flex; align-items: center; gap: var(--pm-gap-6); }
.trend-swatch { display: inline-block; flex: none; }
.trend-swatch--line { width: 14px; height: 2px; background: var(--pm-accent); }
.trend-swatch--bar {
  width: 10px;
  height: 10px;
  border-radius: 2px;
  background: var(--pm-accent-soft);
  border: 1px solid var(--pm-accent);
}

/* reduced-motion：终态直接生效（played 初始为 true，这里再兜一次 ——
 * 万一有人在 JS 里改了 played，CSS 这条仍然保证「不播就是画完」）。 */
@media (prefers-reduced-motion: reduce) {
  .trend-bar,
  .trend-area,
  .trend-line {
    transition: none;
  }
  .trend-bar { transform: scaleY(1); }
  .trend-area { opacity: 1; }
  .trend-line { stroke-dashoffset: 0; }
}
</style>
