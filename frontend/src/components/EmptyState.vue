<script setup>
/**
 * 空状态。
 *
 * 三个要素：图标（装饰，aria-hidden）、一句结论（title）、一句下一步（description），
 * 加上一个可选的主行动。**不写「暂无数据」这类没有信息量的话** ——
 * title 要说清「为什么空」（没有筛选结果 / 还没有创建过 / 加载失败）。
 *
 * 外观全部委托给 ui/YzEmpty.vue；这里只保留旧组件名与旧 prop 名
 * （`action-label` / `@action`），调用方不必改。
 */
import YzEmpty from './ui/YzEmpty.vue'

defineProps({
  title: { type: String, default: '' },
  description: { type: String, default: '' },
  actionLabel: { type: String, default: '' },
  icon: { type: [Object, Function], default: null },
})

defineEmits(['action'])
</script>

<template>
  <YzEmpty
    :title="title"
    :description="description"
    :action-label="actionLabel"
    :icon="icon"
    @action="$emit('action')"
  />
</template>
