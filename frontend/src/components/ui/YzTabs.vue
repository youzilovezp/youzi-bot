<script setup>
/**
 * 页签（Reka Tabs）。
 *
 * 只包「外观 + 无障碍」：激活态下划线由 Reka 的 TabsIndicator 提供，
 * 键盘 ←/→ 切换是 Reka 内置的。内容区由调用方自己按 value 条件渲染
 * （这个仓库的页签内容各自带数据请求，不能靠 TabsContent 强制挂载）。
 */
import { TabsIndicator, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'

defineProps({
  modelValue: { type: [String, Number], default: undefined },
  /** `{ value, label, disabled? }[]` */
  items: { type: Array, default: () => [] },
  /** 触发器的可访问名（整组） */
  ariaLabel: { type: String, default: '页签' },
})

defineEmits(['update:modelValue'])
</script>

<template>
  <TabsRoot
    :model-value="modelValue"
    class="yz-tabs"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <TabsList class="yz-tabs__list" :aria-label="ariaLabel">
      <TabsTrigger
        v-for="item in items"
        :key="String(item.value)"
        :value="item.value"
        :disabled="item.disabled"
        class="yz-tabs__trigger"
      >
        <slot name="trigger" :item="item">{{ item.label }}</slot>
      </TabsTrigger>
      <TabsIndicator class="yz-tabs__indicator" />
    </TabsList>
  </TabsRoot>
</template>
