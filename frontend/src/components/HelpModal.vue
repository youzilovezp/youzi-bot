<template>
  <!-- 用法说明：全站统一的帮助入口（侧栏底部的「用法说明」按钮打开）。
       原来这些句子贴在每页标题正下方（13 处），占掉首屏最显眼的位置，
       其中 4 条还引用内部文档编号。收进这里之后，说明只在用户真去找时出现。 -->
  <n-modal
    :show="show"
    :mask-closable="true"
    preset="card"
    :bordered="false"
    title="用法说明"
    class="help-card pm-modal"
    :style="{ width: 'min(640px, 94vw)' }"
    @update:show="onUpdateShow"
  >
      <p class="note help-lead">
        这里写的是每个页面看什么、怎么用。单个字段旁的小提示仍然留在字段旁边。
      </p>
      <section v-for="s in helpSections" :key="s.id" class="help-sec">
        <h4 class="help-sec-title">{{ s.title }}</h4>
        <p class="help-sec-body">{{ s.body }}</p>
        <!-- detail：多行清单（比如 11 个指标各自是什么意思、往哪个方向好）。
             一行一条，不用小标题堆叠 —— 这里的读者是在查一个具体指标，
             不是在读文章。 -->
        <ul v-if="s.detail" class="help-sec-list">
          <li v-for="(line, i) in s.detail.split('\n')" :key="i">{{ line }}</li>
        </ul>
      </section>
    <template #footer>
      <div class="help-foot">
        <n-button size="small" @click="close">关闭</n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { helpSections } from '../caliberHelp.js'

const props = defineProps({
  show: { type: Boolean, default: false },
})
const emit = defineEmits(['update:show'])

function close() {
  emit('update:show', false)
}

function onUpdateShow(v) {
  emit('update:show', v)
}
</script>

<style scoped>
.help-lead {
  margin-bottom: var(--pm-gap-8);
}

.help-sec {
  padding: var(--pm-gap-10) 0;
  border-top: 1px solid var(--pm-line);
}

.help-sec-title {
  margin-bottom: var(--pm-gap-4);
}

.help-sec-body {
  margin: 0;
  font-size: var(--pm-text-body);
  line-height: 1.6;
  color: var(--pm-ink-soft);
}
/* 指标清单：每行一条，前面用小圆点，不用数字编号 ——
   读的人是在查「返工率是多少意思」，不是在做题。 */
.help-sec-list {
  margin: var(--pm-gap-8) 0 0;
  padding-left: 18px;
  font-size: var(--pm-text-caption);
  line-height: 1.75;
  color: var(--pm-ink-ghost);
}
.help-sec-list li {
  margin: 0;
}

.help-foot {
  display: flex;
  justify-content: flex-end;
  margin-top: var(--pm-gap-12);
}
</style>
