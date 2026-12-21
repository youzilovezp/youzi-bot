<template>
  <!-- 用法说明：全站统一的帮助入口（侧栏底部的「用法说明」按钮打开）。
       原来这些句子贴在每页标题正下方（13 处），占掉首屏最显眼的位置，
       其中 4 条还引用内部文档编号。收进这里之后，说明只在用户真去找时出现。 -->
  <n-modal
    :show="show"
    :mask-closable="true"
    aria-label="用法说明"
    @update:show="onUpdateShow"
  >
    <n-card
      class="help-card"
      title="用法说明"
      style="width: min(640px, 94vw); max-height: 78vh; overflow: auto"
    >
      <p class="note help-lead">
        这里写的是每个页面看什么、怎么用。单个字段旁的小提示仍然留在字段旁边。
      </p>
      <section v-for="s in helpSections" :key="s.id" class="help-sec">
        <h4 class="help-sec-title">{{ s.title }}</h4>
        <p class="help-sec-body">{{ s.body }}</p>
      </section>
      <div class="help-foot">
        <n-button size="small" @click="close">关闭</n-button>
      </div>
    </n-card>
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

.help-foot {
  display: flex;
  justify-content: flex-end;
  margin-top: var(--pm-gap-12);
}
</style>
