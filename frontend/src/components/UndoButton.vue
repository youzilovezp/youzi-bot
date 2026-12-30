<script setup>
/**
 * 撤销按钮：看板卡片与表格行都要有，行为一致，抽出来避免两处各写一遍。
 *
 * 「撤销」可用性由服务端给（can_undo：执行者本人或 lead），前端不自己判权限。
 * 两处都用 ghost 变体：它是审计动作，不是主操作，不该抢卡片上「推进」那一下的视觉重量。
 */
import { LucideUndo2 } from '@lucide/vue'
import YzButton from './ui/YzButton.vue'

defineProps({
  /** 工单行（需要 can_undo 字段） */
  item: { type: Object, default: null },
  /** 命令在途时禁用（卡片上用；表格行不传） */
  disabled: { type: Boolean, default: false },
})
defineEmits(['undo'])
</script>

<template>
  <YzButton
    v-if="item?.can_undo"
    variant="ghost"
    :disabled="disabled"
    @click.stop="$emit('undo')"
  >
    <LucideUndo2 :size="13" aria-hidden="true" />
    撤销
  </YzButton>
</template>
