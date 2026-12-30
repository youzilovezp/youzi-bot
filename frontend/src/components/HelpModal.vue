<script setup>
/**
 * 用法说明：全站统一的帮助入口（侧栏底部的「用法说明」按钮打开）。
 *
 * 原来这些句子贴在每页标题正下方（13 处），占掉首屏最显眼的位置，
 * 其中 4 条还引用内部文档编号。收进这里之后，说明只在用户真去找时出现。
 */
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import { helpSections } from '../caliberHelp.js'

defineProps({
  show: { type: Boolean, default: false },
})

const emit = defineEmits(['update:show'])
</script>

<template>
  <YzModal
    :show="show"
    title="用法说明"
    description="各页面的主要操作与字段说明。"
    width="min(40rem, 94vw)"
    class="help-card"
    @update:show="emit('update:show', $event)"
  >
    <section v-for="s in helpSections" :key="s.id" class="help-sec">
      <h3 class="help-sec-title">{{ s.title }}</h3>
      <p class="help-sec-body">{{ s.body }}</p>
      <!-- detail：多行清单（比如 11 个指标各自是什么意思、往哪个方向好）。
           一行一条，不用小标题堆叠 —— 这里的读者是在查一个具体指标，
           不是在读文章。 -->
      <ul v-if="s.detail" class="help-sec-list">
        <li v-for="(line, i) in s.detail.split('\n')" :key="i">{{ line }}</li>
      </ul>
    </section>

    <template #footer>
      <YzButton @click="emit('update:show', false)">关闭</YzButton>
    </template>
  </YzModal>
</template>

<style scoped>
.help-sec {
  padding: 0.625rem 0;
  border-top: 1px solid var(--yz-line);
}
.help-sec:first-of-type {
  border-top: 0;
  padding-top: 0;
}
.help-sec-title {
  margin: 0 0 0.25rem;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  font-weight: 600;
}
.help-sec-body {
  margin: 0;
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-body);
  line-height: 1.6;
}
/* 指标清单：每行一条，前面用小圆点，不用数字编号 ——
   读的人是在查「返工率是什么意思」，不是在做题。 */
.help-sec-list {
  margin: 0.5rem 0 0;
  padding-left: 1.125rem;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  line-height: 1.75;
}
.help-sec-list li {
  margin: 0;
}
</style>
