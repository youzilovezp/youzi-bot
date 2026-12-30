<script setup>
/**
 * 复选框（Reka Checkbox）。
 *
 * 视觉 16px，命中区用伪元素撑到 24×24（WCAG 2.5.8）。
 * `checked` / `update:checked` 与旧 n-checkbox 对齐（不是 modelValue）。
 */
import { CheckboxIndicator, CheckboxRoot } from 'reka-ui'
import { Check } from '@lucide/vue'
import { cn } from './cn.js'

defineProps({
  checked: { type: [Boolean, String], default: false },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: undefined },
  id: { type: String, default: undefined },
})

defineEmits(['update:checked'])
</script>

<template>
  <label :class="cn('yz-check', disabled && 'yz-check--disabled')">
    <CheckboxRoot
      :model-value="checked"
      :disabled="disabled"
      :id="id"
      :aria-label="ariaLabel"
      class="yz-check__box"
      @update:model-value="$emit('update:checked', $event)"
    >
      <CheckboxIndicator class="yz-check__indicator">
        <Check :size="11" :stroke-width="3" aria-hidden="true" />
      </CheckboxIndicator>
    </CheckboxRoot>
    <span v-if="$slots.default" class="yz-check__label"><slot /></span>
  </label>
</template>
