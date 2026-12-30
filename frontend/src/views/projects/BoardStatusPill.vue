<script setup>
/**
 * 看板状态药丸。
 *
 * 为什么不直接用 boardStatus.js 的 boardStatusClass()：它返回 bl-status--*，
 * 那套类名是上一版组件库的，app.css 里已经没有对应规则（挂了就是裸文本）。
 * 取值仍以 boardStatus.js 的 BOARD_STATUSES 为准（后端与它是同一份），
 * 外观改由这里按 yz-pill / yz-dot 的语义色自己拼。
 */
import { computed } from 'vue'
import { BOARD_STATUSES } from '../../boardStatus.js'

const props = defineProps({
  status: { type: String, default: '' },
})

/** 后端可能给空值：界面上统一说「暂无状态」，与下拉里的第一档一致 */
const label = computed(() => props.status || BOARD_STATUSES[0])
</script>

<template>
  <span class="yz-pill" :class="`yz-pill--${label}`">
    <i class="yz-dot" :class="`yz-dot--${label}`" aria-hidden="true" />
    {{ label }}
  </span>
</template>

<style scoped>
/* 四档状态各占一组语义色：正常=完成、风险=待办、偏离=危险、暂无=空闲。
   颜色只落在药丸与圆点上，不铺大面（Bold 方向的状态色规则）。 */
.yz-pill--暂无状态 {
  color: var(--yz-pill-idle-fg);
  background: var(--yz-pill-idle-bg);
}
.yz-dot--暂无状态 {
  background: var(--yz-state-idle);
}
.yz-pill--正常进度 {
  color: var(--yz-pill-done-fg);
  background: var(--yz-pill-done-bg);
}
.yz-dot--正常进度 {
  background: var(--yz-state-done);
}
.yz-pill--存在风险 {
  color: var(--yz-pill-pending-fg);
  background: var(--yz-pill-pending-bg);
}
.yz-dot--存在风险 {
  background: var(--yz-state-pending);
}
.yz-pill--偏离进度 {
  color: var(--yz-pill-danger-fg);
  background: var(--yz-pill-danger-bg);
}
.yz-dot--偏离进度 {
  background: var(--yz-state-danger);
}
</style>
