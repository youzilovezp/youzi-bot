<script setup>
/**
 * 空状态。
 *
 * 三个要素：图标（装饰，aria-hidden）、一句结论（title）、一句下一步（description），
 * 加上一个可选的主行动。**不写「暂无数据」这类没有信息量的话** ——
 * title 要说清「为什么空」（没有筛选结果 / 还没有创建过 / 加载失败）。
 */
import { Inbox } from '@lucide/vue'
import YzButton from './YzButton.vue'

defineProps({
  title: { type: String, default: '' },
  description: { type: String, default: '' },
  actionLabel: { type: String, default: '' },
  /** 覆盖默认图标（传 lucide 组件） */
  icon: { type: [Object, Function], default: null },
})

defineEmits(['action'])
</script>

<template>
  <div class="yz-empty" role="status">
    <div class="yz-empty__icon" aria-hidden="true">
      <component :is="icon || Inbox" :size="20" />
    </div>
    <p class="yz-empty__title">{{ title }}</p>
    <p v-if="description" class="yz-empty__desc">{{ description }}</p>
    <YzButton v-if="actionLabel" variant="secondary" @click="$emit('action')">
      {{ actionLabel }}
    </YzButton>
  </div>
</template>
