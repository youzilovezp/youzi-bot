<script setup>
/**
 * 当前生效的筛选条件：一眼看清、可逐个移除。
 *
 * 筛选条件散在 URL query 里，用户看不到「现在到底筛了什么」；
 * 这里把它们摊成一排 chip，每个都能单独撤掉。
 */
import { LucideX } from '@lucide/vue'
import YzButton from '../../components/ui/YzButton.vue'

defineProps({
  /** `{ key, label, remove }[]` */
  chips: { type: Array, default: () => [] },
})

defineEmits(['clear'])
</script>

<template>
  <div v-if="chips.length" class="active-filters" role="group" aria-label="当前筛选条件">
    <span v-for="chip in chips" :key="chip.key" class="filter-chip">
      {{ chip.label }}
      <button
        type="button"
        class="filter-chip-x"
        :aria-label="`移除筛选：${chip.label}`"
        @click="chip.remove"
      >
        <LucideX :size="10" aria-hidden="true" />
      </button>
    </span>
    <YzButton size="sm" variant="ghost" @click="$emit('clear')">清除筛选</YzButton>
  </div>
</template>

<style scoped>
.active-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}
.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  height: 1.5rem;
  padding: 0 0.25rem 0 0.5rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-pill);
  background: var(--yz-card);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.filter-chip-x {
  display: grid;
  place-items: center;
  width: 1.5rem;
  height: 1.5rem;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--yz-ink-ghost);
  cursor: pointer;
}
.filter-chip-x:hover {
  background: var(--yz-well);
  color: var(--yz-ink);
}
.filter-chip-x:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 1px;
}
</style>
