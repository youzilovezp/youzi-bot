<script setup>
/**
 * 登录页的背景特效层：交互网格 + 两条流动光带。
 *
 * 两个部件都改写自 Culprit（Apache-2.0）的 InteractiveGridPattern /
 * LoginLightLines，后者又改写自 Inspira UI（MIT）。**纯 CSS + SVG，没有
 * canvas、没有 JS 循环**（替换掉原来自写的 2D canvas 光点网格）。
 *
 * 与 Culprit 的两处不同：
 *   1. **不写色值**。Culprit 的 SVG 里是十六进制色值字面量；本仓库的 D04
 *      静态检查禁止 `.vue` 里出现色值字面量，所以全部走 token（--yz-brand-*）。
 *   2. **网格与光带分成两层**：光带在网格**上面**且 `mix-blend-mode: screen`，
 *      与网格相加而不是被网格线切成一段段方块。
 *
 * 三条硬约束（少一条就是拿可用性换动效）：
 *   1. **整层 pointer-events: none** —— 装饰层永远不允许拦截输入。网格 SVG
 *      铺满视口，不关指针事件就会盖住表单与主题按钮（1440×900 实测过）。
 *   2. `prefers-reduced-motion` 下光带静止（还在那儿，只是不流）。
 *   3. 指针跟随只更新一个 gradient / circle，不引入常驻循环。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

const props = defineProps({
  /** 格子边长（px） */
  cell: { type: Number, default: 56 },
  /** 横向 / 纵向格子数 */
  squares: { type: Array, default: () => [26, 18] },
})

const horizontal = computed(() => props.squares[0])
const vertical = computed(() => props.squares[1])
const total = computed(() => horizontal.value * vertical.value)
const gridW = computed(() => props.cell * horizontal.value)
const gridH = computed(() => props.cell * vertical.value)

/** SVG 里的 id 必须全局唯一（同一页面只挂一个实例，但别赌） */
const uid = Math.random().toString(36).slice(2, 9)
const glowId = `yz-grid-glow-${uid}`

const svgEl = ref(null)
const hovered = ref(null)
const pointer = ref({ x: 0, y: 0, active: false })
const GLOW_RADIUS = 280

function getX(i) {
  return (i % horizontal.value) * props.cell
}
function getY(i) {
  return Math.floor(i / horizontal.value) * props.cell
}

function updatePointer(e) {
  const svg = svgEl.value
  if (!svg || typeof svg.createSVGPoint !== 'function') return
  const matrix = svg.getScreenCTM()
  if (!matrix) return
  const pt = svg.createSVGPoint()
  pt.x = e.clientX
  pt.y = e.clientY
  const local = pt.matrixTransform(matrix.inverse())
  pointer.value = { x: local.x, y: local.y, active: true }
  const col = Math.floor(local.x / props.cell)
  const row = Math.floor(local.y / props.cell)
  hovered.value =
    col >= 0 && col < horizontal.value && row >= 0 && row < vertical.value
      ? row * horizontal.value + col
      : null
}

function clearPointer() {
  hovered.value = null
  pointer.value = { ...pointer.value, active: false }
}

onMounted(() => {
  window.addEventListener('pointermove', updatePointer, { passive: true })
  document.documentElement.addEventListener('pointerleave', clearPointer)
})

onUnmounted(() => {
  window.removeEventListener('pointermove', updatePointer)
  document.documentElement.removeEventListener('pointerleave', clearPointer)
})
</script>

<template>
  <div class="yz-backdrop" aria-hidden="true">
    <!-- 层 1：交互网格（指针经过时一团跟随的光斑 + 点亮所在格） -->
    <svg
      ref="svgEl"
      class="yz-backdrop__grid"
      :viewBox="`0 0 ${gridW} ${gridH}`"
      preserveAspectRatio="xMidYMid slice"
      focusable="false"
    >
      <defs>
        <radialGradient :id="glowId" gradientUnits="userSpaceOnUse" :cx="pointer.x" :cy="pointer.y" :r="GLOW_RADIUS">
          <stop offset="0%" stop-color="currentColor" stop-opacity="0.22" />
          <stop offset="40%" stop-color="currentColor" stop-opacity="0.09" />
          <stop offset="100%" stop-color="currentColor" stop-opacity="0" />
        </radialGradient>
      </defs>
      <!-- 指针没动过时不渲染这个圆：初始 cx/cy 都是 0，而 viewBox 被
           preserveAspectRatio="slice" 裁切后，r=280 的圆边缘会扫进视口右下角，
           画出一条不该有的弧线（实测截图）。不画比「画在看不见的地方」更确定。 -->
      <circle
        v-if="pointer.active"
        :cx="pointer.x"
        :cy="pointer.y"
        :r="GLOW_RADIUS"
        :fill="`url(#${glowId})`"
        class="yz-backdrop__glow"
      />
      <rect
        v-for="(_, i) in total"
        :key="i"
        :x="getX(i)"
        :y="getY(i)"
        :width="cell"
        :height="cell"
        class="yz-backdrop__cell"
        :class="{ 'yz-backdrop__cell--on': hovered === i }"
      />
    </svg>

    <!-- 层 2：两条流动光带（画在网格上面，screen 混合，网格不再切碎它） -->
    <svg
      class="yz-backdrop__lines"
      viewBox="0 0 1200 700"
      preserveAspectRatio="xMidYMid slice"
      focusable="false"
    >
      <defs>
        <!-- 品牌五色取自 token（logo 同款颜料）：橙 → 粉 → 紫 → 蓝 -->
        <linearGradient :id="`yz-ll-one-${uid}`" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="var(--yz-brand-warm)" stop-opacity="0" />
          <stop offset="15%" stop-color="var(--yz-brand-warm)" stop-opacity="0.8" />
          <stop offset="39%" stop-color="var(--yz-brand-rose)" stop-opacity="0.95" />
          <stop offset="63%" stop-color="var(--yz-brand-violet)" stop-opacity="0.9" />
          <stop offset="85%" stop-color="var(--yz-brand-4)" stop-opacity="0.8" />
          <stop offset="100%" stop-color="var(--yz-brand-4)" stop-opacity="0" />
        </linearGradient>
        <linearGradient :id="`yz-ll-two-${uid}`" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="var(--yz-brand-4)" stop-opacity="0" />
          <stop offset="17%" stop-color="var(--yz-brand-4)" stop-opacity="0.75" />
          <stop offset="43%" stop-color="var(--yz-brand-violet)" stop-opacity="0.85" />
          <stop offset="69%" stop-color="var(--yz-brand-rose)" stop-opacity="0.8" />
          <stop offset="89%" stop-color="var(--yz-brand-warm)" stop-opacity="0.6" />
          <stop offset="100%" stop-color="var(--yz-brand-warm)" stop-opacity="0" />
        </linearGradient>
        <filter :id="`yz-ll-wide-${uid}`" x="-20%" y="-200%" width="140%" height="500%">
          <feGaussianBlur stdDeviation="17" />
        </filter>
        <filter :id="`yz-ll-tight-${uid}`" x="-20%" y="-200%" width="140%" height="500%">
          <feGaussianBlur stdDeviation="7" />
        </filter>
        <filter :id="`yz-ll-spark-${uid}`" x="-60%" y="-400%" width="220%" height="900%">
          <feGaussianBlur stdDeviation="5" />
        </filter>
      </defs>

      <!-- 第一条：屏幕偏上。三层叠出体积：粗辉光 + 主干 + 细芯，再加一段沿路径跑的高光 -->
      <g class="yz-ll yz-ll--one">
        <path
          class="yz-ll__halo"
          d="M -200 320 C 120 200, 340 430, 660 270 S 1120 160, 1400 300"
          :stroke="`url(#yz-ll-one-${uid})`"
          stroke-width="26"
          :filter="`url(#yz-ll-wide-${uid})`"
        />
        <path
          class="yz-ll__core"
          d="M -200 320 C 120 200, 340 430, 660 270 S 1120 160, 1400 300"
          :stroke="`url(#yz-ll-one-${uid})`"
          stroke-width="7"
          :filter="`url(#yz-ll-tight-${uid})`"
        />
        <path
          class="yz-ll__core"
          d="M -200 320 C 120 200, 340 430, 660 270 S 1120 160, 1400 300"
          :stroke="`url(#yz-ll-one-${uid})`"
          stroke-width="1.8"
        />
        <path
          class="yz-ll__spark"
          d="M -200 320 C 120 200, 340 430, 660 270 S 1120 160, 1400 300"
          stroke="currentColor"
          stroke-width="3"
          :filter="`url(#yz-ll-spark-${uid})`"
        />
      </g>

      <!-- 第二条：反向配色，屏幕偏下，与第一条交叉 -->
      <g class="yz-ll yz-ll--two">
        <path
          class="yz-ll__halo"
          d="M -200 480 C 180 560, 420 380, 760 470 S 1180 560, 1400 430"
          :stroke="`url(#yz-ll-two-${uid})`"
          stroke-width="19"
          :filter="`url(#yz-ll-wide-${uid})`"
        />
        <path
          class="yz-ll__core"
          d="M -200 480 C 180 560, 420 380, 760 470 S 1180 560, 1400 430"
          :stroke="`url(#yz-ll-two-${uid})`"
          stroke-width="5"
          :filter="`url(#yz-ll-tight-${uid})`"
        />
        <path
          class="yz-ll__core"
          d="M -200 480 C 180 560, 420 380, 760 470 S 1180 560, 1400 430"
          :stroke="`url(#yz-ll-two-${uid})`"
          stroke-width="1.3"
        />
        <path
          class="yz-ll__spark yz-ll__spark--slow"
          d="M -200 480 C 180 560, 420 380, 760 470 S 1180 560, 1400 430"
          stroke="currentColor"
          stroke-width="2.4"
          :filter="`url(#yz-ll-spark-${uid})`"
        />
      </g>
    </svg>

    <!-- 层 3：四周压暗，把视线收到中间的表单 -->
    <div class="yz-backdrop__vignette"></div>
  </div>
</template>

<style scoped>
.yz-backdrop {
  position: absolute;
  inset: 0;
  overflow: hidden;
  /* 装饰层永远不拦截输入：网格 SVG 铺满视口，不关指针事件会吞掉表单点击 */
  pointer-events: none;
  color: var(--yz-brand-4);
  background: var(--yz-base);
}

.yz-backdrop__grid,
.yz-backdrop__lines {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
.yz-backdrop__grid {
  color: var(--yz-accent);
}
.yz-backdrop__glow {
  /* stroke 会从 svg 继承下来（cell 用了 stroke），不加这一条光斑圆会带
     一圈 1px 描边 —— 暗底上就是一个不该有的细圆环（实测截图）。 */
  stroke: none;
}
.yz-backdrop__cell {
  fill: transparent;
  stroke: var(--yz-line);
  stroke-width: 1;
  transition: fill var(--yz-dur) var(--yz-ease);
}
.yz-backdrop__cell--on {
  fill: var(--yz-accent-tint);
}

/* 光带：形状用 d: path() 做关键帧插值（蜿蜒起伏，不是直线平移）；
 * 高光用 stroke-dasharray 沿同一条路径流动。两条周期与速度都不同，永不同步。
 *
 * 混合模式按主题分：暗底用 screen（与网格相加）；亮底用 screen 会把彩色
 * 洗白成看不见（实测截图对比），所以亮色走 normal —— 光带画在网格上面，
 * 网格线不会切碎它。 */
.yz-backdrop__lines {
  mix-blend-mode: normal;
  /* 亮底上 normal 混合的色彩很实，压到背景的位置去（否则抢表单的注意力） */
  opacity: 0.55;
}
:global(.dark) .yz-backdrop__lines {
  mix-blend-mode: screen;
  opacity: 1;
}
.yz-ll {
  fill: none;
  stroke-linecap: round;
}
.yz-ll--one {
  animation: yz-ll-morph-one 18s ease-in-out infinite;
}
.yz-ll--two {
  animation: yz-ll-morph-two 26s ease-in-out infinite;
}
@keyframes yz-ll-morph-one {
  0%, 100% {
    d: path('M -200 320 C 120 200, 340 430, 660 270 S 1120 160, 1400 300');
  }
  50% {
    d: path('M -200 300 C 140 380, 380 180, 680 330 S 1100 260, 1400 250');
  }
}
@keyframes yz-ll-morph-two {
  0%, 100% {
    d: path('M -200 480 C 180 560, 420 380, 760 470 S 1180 560, 1400 430');
  }
  50% {
    d: path('M -200 450 C 200 400, 440 540, 780 430 S 1160 470, 1400 480');
  }
}

/* 沿路径跑的高光：一段短 dash，offset 从 0 跑到整条路径长 */
.yz-ll__spark {
  stroke-dasharray: 160 1800;
  animation: yz-ll-run 9s linear infinite;
  opacity: 0.75;
}
.yz-ll__spark--slow {
  stroke-dasharray: 120 1800;
  animation-duration: 13s;
}
@keyframes yz-ll-run {
  from {
    stroke-dashoffset: 1960;
  }
  to {
    stroke-dashoffset: 0;
  }
}

.yz-backdrop__vignette {
  position: absolute;
  inset: 0;
  background: radial-gradient(
    120% 90% at 50% 45%,
    transparent 35%,
    var(--yz-base) 100%
  );
}

/* 深色下：网格线与光带都更亮一档（暗底上低透明度等于看不见） */
:global(.dark) .yz-backdrop {
  background: var(--yz-base);
}
:global(.dark) .yz-backdrop__cell {
  stroke: var(--yz-line-strong);
}
:global(.dark) .yz-backdrop__cell--on {
  fill: var(--yz-accent-tint);
}

/* reduced-motion：光带静止（还在那儿，只是不流） */
@media (prefers-reduced-motion: reduce) {
  .yz-ll--one,
  .yz-ll--two,
  .yz-ll__spark {
    animation: none;
  }
  .yz-ll__spark {
    stroke-dasharray: none;
    opacity: 0.3;
  }
}

/* 窄屏：表单是唯一的主角，背景再淡一档 */
@media (max-width: 760px) {
  .yz-backdrop__lines {
    opacity: 0.3;
  }
  :global(.dark) .yz-backdrop__lines {
    opacity: 0.5;
  }
}
</style>
