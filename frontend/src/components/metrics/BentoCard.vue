/**
 * 单张 Bento 指标卡。
 *
 * 为什么单独一个组件而不是在父组件里 `items.map()` 调 composable：
 * composable 必须在 setup 顶层、按固定顺序调用。放进 map 里，items 的长度或
 * 身份一变，watch 的 source 还指着旧对象，滚动就永远不触发了。
 * 一张卡一个实例，一次 useRollingNumber，天然稳。
 *
 * **数据表面不透明**（Glass Boundary Rule）：卡背后是表格，
 * 所以不用玻璃、不用动效背景；只挂聚光与描边辉光（指针位置是状态，不是表面）。
 *
 * 类名契约：`.stat-card` / `.stat-label` / `.stat-value` / `.stat-sub` 全部保留
 * （回归断言 `.stat-value` 有 tabular-nums、深浅色脚本查这些类的对比度）。
 */
<script setup>
import { computed } from 'vue'
import { useSpotlight } from '../../composables/useSpotlight.js'
import { useRollingNumber } from '../../composables/useRollingNumber.js'

const props = defineProps({
  /** 指标名 */
  label: { type: String, required: true },
  /** 指标值：数字会滚动；带单位的字符串原样显示 */
  value: { type: [Number, String], default: '—' },
  /** 指标下面那行说明（口径 / 分母 / 样本量） */
  sub: { type: String, default: '' },
  /** 主卡：跨两列、数字更大 */
  hero: { type: Boolean, default: false },
  /** 语义：plain / accent / done / warn / danger —— 只影响描边与进度条色 */
  tone: { type: String, default: 'plain' },
  /** 迷你进度条的比例（0..1）。缺省不画条 */
  progress: { type: Number, default: null },
})

const { onPointerMove } = useSpotlight()

/** 只有纯数字才滚：带单位的文本（「3.2 天」「—」）滚起来没有意义。 */
const numeric = computed(() =>
  typeof props.value === 'number' && Number.isFinite(props.value) ? props.value : null
)

/**
 * 数字滚动：值变了才滚（首次不滚），所以第一次渲染就是最终值，
 * 不会出现「从 0 滚上来像还在加载」。
 * source 读 computed —— 父组件换值时这里自然跟着变。
 */
const rolled = useRollingNumber(() => numeric.value ?? 0)

/** 显示的文本：能滚的取滚动值（取整），否则原样。 */
const shown = computed(() => (numeric.value == null ? props.value : Math.round(rolled.value)))

/** 进度条宽度（0..100），四舍五入到整数百分比 */
const progressPct = computed(() => {
  const p = props.progress
  if (p == null || !Number.isFinite(p)) return null
  return Math.max(0, Math.min(100, Math.round(p * 100)))
})
</script>

<template>
  <div
    class="stat-card bento-card pm-spotlight pm-glow-edge"
    :class="[`bento-card--${tone}`, { 'bento-card--hero': hero }]"
    @pointermove="onPointerMove"
  >
    <span class="stat-label">{{ label }}</span>
    <span class="stat-value tabular-nums" :class="{ 'is-rolling': rolled.rolling }">
      {{ shown }}
    </span>
    <span v-if="sub" class="stat-sub">{{ sub }}</span>

    <!-- 主卡的迷你分布条：把「占比」直接画出来，不用再点进表格看 -->
    <span
      v-if="progressPct != null"
      class="bento-progress"
      :class="`bento-progress--${tone}`"
      role="img"
      :aria-label="`${label}：${progressPct}%`"
    >
      <span class="bento-progress-fill" :style="{ width: `${progressPct}%` }"></span>
    </span>
  </div>
</template>

<style scoped>
.bento-card {
  min-width: 0;
  /* 覆盖 global.css 的 .stat-card：主卡要更大的数字与更松的留白 */
  gap: 4px;
}
.bento-card--hero {
  grid-column: span 2;
  padding: var(--pm-gap-16) var(--pm-gap-20);
}
.bento-card--hero .stat-value {
  font-size: var(--pm-text-stat-lg);
  line-height: 1.1;
}

/* 语义描边：只给「需要提醒」的卡（逾期 / 到期），不铺大面 */
.bento-card--warn {
  border-color: var(--pm-tag-warning-border);
}
.bento-card--danger {
  border-color: var(--pm-tag-error-border);
}

/* 迷你进度条：细、低对比，条本身是数据，不抢数字的注意力 */
.bento-progress {
  display: block;
  margin-top: var(--pm-gap-8);
  height: 4px;
  border-radius: 999px;
  background: var(--pm-surface-well);
  overflow: hidden;
}
.bento-progress-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--pm-accent);
  transition: width var(--pm-dur-slow) var(--pm-ease);
}
.bento-progress--done .bento-progress-fill {
  background: var(--pm-status-done-fg);
}
.bento-progress--warn .bento-progress-fill {
  background: var(--pm-tag-warning-fg);
}
.bento-progress--danger .bento-progress-fill {
  background: var(--pm-tag-error-fg);
}

/* 手机：单列网格里主卡不再跨列（跨 2 等于跨出网格） */
@media (max-width: 560px) {
  .bento-card--hero {
    grid-column: span 1;
  }
}
</style>
