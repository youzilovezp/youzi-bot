<script setup>
/**
 * 顶部 KPI 摘要条：每张卡都是一个快捷筛选，不是静态展示。
 *
 * 拆出来是因为 Projects.vue 超了 500 行守则；这四张卡各自带数字滚动与
 * 选中态，逻辑自洽，放一起正好。
 */
import { computed } from 'vue'
import { useRollingNumber } from '../../composables/useRollingNumber.js'
import { useSpotlight } from '../../composables/useSpotlight.js'
import { isStalled } from '../../utils/health.js'

const props = defineProps({
  /** 全部项目行（未筛选）：顶部数字是全局计数，不随筛选变 */
  rows: { type: Array, default: () => [] },
  /** 当前是否处于「我接手的」筛选 */
  mineOnly: { type: Boolean, default: false },
  /** 当前是否没有任何筛选（=「全部项目」卡选中） */
  allActive: { type: Boolean, default: false },
  /** 当前是否处于「有风险的」筛选 */
  riskActive: { type: Boolean, default: false },
  /** 当前是否处于「偏离进度」筛选 */
  offTrackActive: { type: Boolean, default: false },
})

const emit = defineEmits(['toggle-mine', 'pick-all', 'pick-risk', 'pick-off-track'])

const { onPointerMove: onSpotlight } = useSpotlight()

const myCount = computed(() => props.rows.filter((r) => r.i_take_it).length)
const riskCount = computed(
  () =>
    props.rows.filter(
      (r) => r.open_high_severity > 0 || r.overdue_milestones > 0 || isStalled(r.stay_days)
    ).length
)
const offTrackCount = computed(() => props.rows.filter((r) => r.board_status === '偏离进度').length)

/*
 * 数字滚动：这四张卡点了会筛表格，数字变了用户正盯着它 ——
 * 直接跳过去会让人怀疑「是不是筛错了」，滚一下就清楚了。
 * 首次不滚（useRollingNumber 的 watch 不 immediate），从 0 滚会像在加载。
 */
const rolledMyCount = useRollingNumber(() => myCount.value)
const rolledAllCount = useRollingNumber(() => props.rows.length)
const rolledRisk = useRollingNumber(() => riskCount.value)
const rolledOffTrack = useRollingNumber(() => offTrackCount.value)
</script>

<template>
  <div class="yz-kpi-strip" role="group" aria-label="项目列表摘要（全局计数）">
    <!-- 「我接手的」放在最前：研发/PM 打开这一页，第一个要看的通常就是
         「我手上的那几个怎么样了」。没接手任何项目的人看不到这张卡
         （否则就是个恒为 0 的摆设）。 -->
    <button
      v-if="myCount > 0"
      type="button"
      class="yz-kpi yz-spotlight yz-glow-edge"
      :class="{ 'yz-kpi--active': mineOnly }"
      :aria-pressed="mineOnly"
      @pointermove="onSpotlight"
      @click="emit('toggle-mine')"
    >
      <span class="yz-kpi__label">我接手的</span>
      <span class="yz-kpi__value" :class="{ 'is-rolling': rolledMyCount.rolling }">
        {{ Math.round(rolledMyCount.value) }}
      </span>
      <span class="yz-kpi__sub">我当前负责的项目</span>
    </button>

    <button
      type="button"
      class="yz-kpi yz-spotlight yz-glow-edge"
      :class="{ 'yz-kpi--active': allActive }"
      :aria-pressed="allActive"
      @pointermove="onSpotlight"
      @click="emit('pick-all')"
    >
      <span class="yz-kpi__label">全部项目</span>
      <span class="yz-kpi__value" :class="{ 'is-rolling': rolledAllCount.rolling }">
        {{ Math.round(rolledAllCount.value) }}
      </span>
      <span class="yz-kpi__sub">当前全部在库项目</span>
    </button>

    <button
      type="button"
      class="yz-kpi yz-spotlight yz-glow-edge"
      :class="{ 'yz-kpi--active': riskActive, 'yz-kpi--alert': riskCount > 0 }"
      :aria-pressed="riskActive"
      @pointermove="onSpotlight"
      @click="emit('pick-risk')"
    >
      <span class="yz-kpi__label">有风险的</span>
      <span
        class="yz-kpi__value"
        :class="{ 'yz-kpi__value--danger': riskCount > 0, 'is-rolling': rolledRisk.rolling }"
      >
        {{ Math.round(rolledRisk.value) }}
      </span>
      <span class="yz-kpi__sub">高优先级问题没关 · 里程碑逾期 · 停滞</span>
    </button>

    <button
      type="button"
      class="yz-kpi yz-spotlight yz-glow-edge"
      :class="{ 'yz-kpi--active': offTrackActive }"
      :aria-pressed="offTrackActive"
      @pointermove="onSpotlight"
      @click="emit('pick-off-track')"
    >
      <span class="yz-kpi__label">偏离进度</span>
      <span class="yz-kpi__value" :class="{ 'is-rolling': rolledOffTrack.rolling }">
        {{ Math.round(rolledOffTrack.value) }}
      </span>
      <span class="yz-kpi__sub">看板状态为偏离进度</span>
    </button>
  </div>
</template>

<style scoped>
.yz-kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 1rem;
}
@media (max-width: 900px) {
  .yz-kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 480px) {
  .yz-kpi-strip {
    grid-template-columns: minmax(0, 1fr);
  }
}
/* 有风险的卡：有值时只描一道危险边，底色不动 ——
   警示靠描边与数字色，不铺危险色大面。 */
.yz-kpi--alert {
  border-color: var(--yz-danger-border);
}
.yz-kpi__value--danger {
  color: var(--yz-danger);
}
</style>
