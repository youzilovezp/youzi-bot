<template>
  <!-- 撤销按钮：看板卡片与表格行都要有，行为一致，抽出来避免两处各写一遍。
       「撤销」可用性由服务端给（can_undo：执行者本人或 lead）。 -->
  <n-button
    v-if="item?.can_undo"
    size="small"
    :quaternary="quaternary"
    :disabled="disabled"
    @click.stop="$emit('undo')"
  >
    撤销
  </n-button>
</template>

<script setup>
defineProps({
  /** 工单行（需要 can_undo 字段） */
  item: { type: Object, default: null },
  /** 看板卡片用 quaternary（次要动作），表格行用实心 */
  quaternary: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})
defineEmits(['undo'])
</script>
