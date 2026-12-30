<script setup>
/**
 * 可排序的表头按钮。
 *
 * 整格可点、键盘可达；方向只由这里的图标表达 ——
 * vxe 自带的上下双箭头已被 vxe-table.css 按 .sort-th 关掉，
 * 一套表头不能画两个方向指示。
 */
import { computed } from 'vue'
import { ArrowDown, ArrowUp, ArrowUpDown } from '@lucide/vue'

const props = defineProps({
  label: { type: String, required: true },
  field: { type: String, required: true },
  sortBy: { type: String, default: '' },
  order: { type: String, default: null },
  /** right：数字列，图标跟着右对齐 */
  align: { type: String, default: 'left' },
})

const emit = defineEmits(['toggle'])

const active = computed(() => props.sortBy === props.field)

/** 无障碍名称带当前方向：读屏用户点之前就知道会发生什么 */
const ariaLabel = computed(() => {
  if (!active.value) return `${props.label}，点击排序`
  const dir = props.order === 'asc' ? '升序' : '降序'
  return `${props.label}，当前${dir}，点击切换排序方向`
})
</script>

<template>
  <button
    type="button"
    class="sort-head"
    :class="{ 'sort-head--right': align === 'right', 'sort-head--active': active }"
    :aria-label="ariaLabel"
    @click.stop="emit('toggle', field)"
  >
    <span>{{ label }}</span>
    <ArrowUpDown v-if="!active" class="sort-icon" :size="12" aria-hidden="true" />
    <ArrowUp v-else-if="order === 'asc'" class="sort-icon" :size="12" aria-hidden="true" />
    <ArrowDown v-else class="sort-icon" :size="12" aria-hidden="true" />
  </button>
</template>

<style scoped>
.sort-head {
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
  gap: 0.25rem;
  width: 100%;
  min-height: 1.5rem;
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  font-size: var(--yz-text-caption);
  font-weight: 500;
  color: var(--yz-ink-soft);
  cursor: pointer;
  text-align: left;
  white-space: nowrap;
}
.sort-head--right {
  justify-content: flex-end;
}
.sort-head:hover,
.sort-head--active {
  color: var(--yz-ink);
}
.sort-head:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: var(--yz-radius-control);
}
.sort-icon {
  flex: none;
  color: currentColor;
}
</style>
