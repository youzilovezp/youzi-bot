<template>
  <!-- 累积完成趋势图：度量页的「近 N 日累积完成趋势」。
       统一单 Y 轴（柱与折线同一根刻度尺，不画双轴误导高低比较），
       带 Y 轴刻度值、横向网格线、X 轴日期（30 天时抽稀防重叠）、
       图例与每个点的 title 悬浮数值。

       入场：折线沿路径描绘、柱从基线生长、区域渐变填充。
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
        <!-- 区域渐变：只改 fill-opacity，颜色取 --yz-accent（不写色值字面量） -->
        <linearGradient id="trend-area-grad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="var(--yz-accent)" stop-opacity="0.24" />
          <stop offset="1" stop-color="var(--yz-accent)" stop-opacity="0" />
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
        :class="{ 'trend-bar--on': hoverIndex === i }"
        :style="{ '--bar-delay': `${barDelay(i)}ms` }"
      >
        <title>{{ p.fullDate }}：当天完成 {{ p.closed }} 条，累积完成 {{ p.cumulative }} 条</title>
      </rect>

      <!-- 悬停竖线：把「正在读哪一天」对齐到 X 轴，比只放大一个点更容易看准 -->
      <line
        v-if="hovered"
        class="trend-guide"
        :x1="hovered.x"
        :x2="hovered.x"
        :y1="PAD_T"
        :y2="PAD_T + plotH"
      />

      <!-- 累积完成折线与数据点 -->
      <polyline :points="linePoints" class="trend-line" pathLength="1" />
      <g v-for="(p, i) in points" :key="`c${i}`">
        <!-- 悬停光环：只画在当前点，transform / opacity 过渡（不逐帧改 r） -->
        <circle
          :cx="p.x"
          :cy="p.y"
          :r="HALO_R"
          class="trend-halo"
          :class="{ 'trend-halo--on': hoverIndex === i }"
        />
        <circle
          :cx="p.x"
          :cy="p.y"
          :r="DOT_R"
          class="trend-dot"
          :class="{
            'trend-dot--on': hoverIndex === i,
            'trend-dot--last': i === points.length - 1,
          }"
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
        <text
          :x="tooltipBox.x + tooltipBox.w / 2"
          :y="tooltipBox.y + 19"
          text-anchor="middle"
          class="trend-tooltip-text"
        >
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

/** 数据点半径与悬停光环半径：光环是「当前读的是这个点」的提示，不改读数 */
const DOT_R = 2.8
const HALO_R = 9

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

/**
 * 柱的错峰延迟：整排柱在 120ms 内依次起步。
 * 按「序号 / 总数」摊开而不是「序号 × 固定间隔」—— 30 天时固定间隔会把
 * 最后一根柱推到 400ms 之后，读起来像「图还没画完」。
 */
function barDelay(i) {
  const n = points.value.length
  if (n <= 1) return 0
  return Math.round((i / (n - 1)) * 120)
}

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
  padding-top: 0.5rem;
  min-width: 0;
}
.chart {
  width: 100%;
  height: auto;
  aspect-ratio: 720 / 200;
  max-height: 14.375rem;
  display: block;
  overflow: visible;
}
.trend-grid {
  stroke: var(--yz-line);
  stroke-width: 1;
}
.trend-y-label {
  font-size: var(--yz-text-micro);
  fill: var(--yz-ink-ghost);
  font-variant-numeric: tabular-nums;
}
.trend-bar {
  fill: var(--yz-accent-tint-strong);
  stroke: var(--yz-accent);
  stroke-opacity: 0.35;
  stroke-width: 1;
  /* 柱从基线长出来：transform-origin 在柱底，scaleY 0 → 1 */
  transform-box: fill-box;
  transform-origin: bottom;
  transform: scaleY(0);
  transition:
    transform 420ms var(--yz-ease) var(--bar-delay, 0ms),
    fill var(--yz-dur-fast) var(--yz-ease),
    stroke-opacity var(--yz-dur-fast) var(--yz-ease);
}
.is-drawn .trend-bar {
  transform: scaleY(1);
}
/* 悬停的那根柱提亮：柱是「当天完成」，点亮它等于说「读的是这一天」 */
.trend-bar--on {
  fill: var(--yz-accent);
  stroke-opacity: 1;
}
.trend-area {
  opacity: 0;
  transition: opacity 520ms var(--yz-ease) 120ms;
}
.is-drawn .trend-area {
  opacity: 1;
}
.trend-line {
  fill: none;
  stroke: var(--yz-accent);
  stroke-width: 2;
  stroke-linejoin: round;
  stroke-linecap: round;
  /* pathLength=1 把路径归一化成 1，dasharray 就能直接写 1 / 1 */
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  transition: stroke-dashoffset 640ms var(--yz-ease);
}
.is-drawn .trend-line {
  stroke-dashoffset: 0;
}
.trend-dot {
  fill: var(--yz-card);
  stroke: var(--yz-accent);
  stroke-width: 2;
  transition:
    fill var(--yz-dur-fast) var(--yz-ease),
    stroke-width var(--yz-dur-fast) var(--yz-ease);
}
/* 终点实心：曲线的落点是这一屏最该读的数（= 累积完成总数，与图例同源） */
.trend-dot--last {
  fill: var(--yz-accent);
}
.trend-dot--on {
  fill: var(--yz-accent);
  stroke-width: 3;
}
/* 悬停光环：一圈强调色浅底，缩放进来（只动 transform / opacity） */
.trend-halo {
  fill: var(--yz-accent-tint-strong);
  opacity: 0;
  transform-box: fill-box;
  transform-origin: center;
  transform: scale(0.4);
  transition:
    opacity var(--yz-dur-fast) var(--yz-ease),
    transform var(--yz-dur) var(--yz-ease);
}
.trend-halo--on {
  opacity: 0.9;
  transform: scale(1);
}
.trend-guide {
  stroke: var(--yz-line-emphasis);
  stroke-width: 1;
  stroke-dasharray: 2 3;
}
.trend-tooltip-bg {
  fill: var(--yz-card);
  stroke: var(--yz-line-strong);
  filter: drop-shadow(0 2px 4px var(--yz-overlay));
}
.trend-tooltip-text {
  font-size: var(--yz-text-micro);
  fill: var(--yz-ink);
  font-variant-numeric: tabular-nums;
}
.trend-axis {
  display: flex;
  justify-content: space-between;
  margin-top: 0.25rem;
}
.trend-tick {
  flex: 1;
  text-align: center;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  white-space: nowrap;
}
.trend-tick:first-child { text-align: left; }
.trend-tick:last-child { text-align: right; }
.trend-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  margin-top: 0.625rem;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.trend-legend b { color: var(--yz-ink); }
.trend-legend-item { display: inline-flex; align-items: center; gap: 0.375rem; }
.trend-swatch { display: inline-block; flex: none; }
.trend-swatch--line { width: 0.875rem; height: 2px; background: var(--yz-accent); }
.trend-swatch--bar {
  width: 0.625rem;
  height: 0.625rem;
  border-radius: 2px;
  background: var(--yz-accent-tint-strong);
  border: 1px solid var(--yz-accent);
}

/* reduced-motion：终态直接生效（played 初始为 true，这里再兜一次 ——
 * 万一有人在 JS 里改了 played，CSS 这条仍然保证「不播就是画完」）。 */
@media (prefers-reduced-motion: reduce) {
  .trend-bar,
  .trend-area,
  .trend-line,
  .trend-halo {
    transition: none;
  }
  .trend-bar { transform: scaleY(1); }
  .trend-area { opacity: 1; }
  .trend-line { stroke-dashoffset: 0; }
  .trend-halo { transform: scale(1); }
}
</style>
