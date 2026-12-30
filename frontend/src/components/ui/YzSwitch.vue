<script setup>
/**
 * 开关（Reka Switch）。角色是 switch，读屏播报「开/关」而不是「选中/未选中」。
 */
import { SwitchRoot, SwitchThumb } from 'reka-ui'

defineProps({
  modelValue: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: undefined },
  id: { type: String, default: undefined },
})

defineEmits(['update:modelValue'])
</script>

<template>
  <SwitchRoot
    :model-value="modelValue"
    :disabled="disabled"
    :id="id"
    :aria-label="ariaLabel"
    class="yz-switch"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <SwitchThumb class="yz-switch__thumb" />
  </SwitchRoot>
</template>
