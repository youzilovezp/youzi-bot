<script setup>
/**
 * KPI 数字：值变了就滚过去。
 *
 * 用法：
 *   <YzKpiNumber :value="summary.total" />
 *   <YzKpiNumber :value="summary.overdue" tone="danger" />
 *
 * 渲染成 `<span class="yz-kpi__value">`，所以调用方写
 * `<span class="yz-kpi__value"><YzKpiNumber … /></span>` 是错的 ——
 * 类名只能有一层，回归脚本读的就是 `.yz-kpi__value` 的文本。
 *
 * 为什么滚：这些数字是「点卡片即筛选」的工作台入口，数字一变
 * 用户正盯着它。直接跳过去会让人怀疑「是不是筛错了」，滚一下就清楚了。
 *
 * 为什么不引 odometer 库（@number-flow/vue 已装但没启用）：
 *   number-flow 用 shadow DOM 渲染数字，shadow 里的文本不进
 *   `innerText` —— 回归脚本读 KPI 数字会读到空串。
 *   这里是纯文本 + 颜色提亮，DOM 契约不变。
 *
 * 首次不滚（useRollingNumber 的 watch 不 immediate）：用户第一次看到时
 * 数字已经在那儿，从 0 滚起来会像在加载。
 */
import { computed } from 'vue'
import { useRollingNumber } from '../../composables/useRollingNumber.js'

const props = defineProps({
  /** 目标数值 */
  value: { type: [Number, String], default: 0 },
  /** 语义色调：danger / warn / accent —— 只改颜色，不改滚动 */
  tone: { type: String, default: '' },
  /** 非数字时的占位（用于「—」） */
  placeholder: { type: String, default: '—' },
})

const rolled = useRollingNumber(() => {
  const n = Number(props.value)
  return Number.isFinite(n) ? n : 0
})

/** 非数字（null / undefined / '—'）直接显示占位，不参与滚动。 */
const isNumeric = computed(() => {
  const n = Number(props.value)
  return props.value !== null && props.value !== undefined && props.value !== '' && Number.isFinite(n)
})

const text = computed(() => (isNumeric.value ? String(Math.round(rolled.value)) : props.placeholder))

const classes = computed(() => [
  'yz-kpi__value',
  props.tone && `yz-kpi__value--${props.tone}`,
  rolled.rolling && 'is-rolling',
])
</script>

<template>
  <span :class="classes">{{ text }}</span>
</template>
