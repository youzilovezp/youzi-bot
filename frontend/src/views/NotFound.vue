<template>
  <!-- catch-all 路由（router.js 末尾）：坏链接 / 过期书签落在这里。
       之前没有兜底路由：内容区是空壳，侧栏高亮兜到「设置」，
       用户既不知道发生了什么，也会被引到一个无关页面（A4）。 -->
  <div>
    <h2 id="page-title">页面不存在</h2>
    <div class="note">
      这个地址没有对应的页面，可能是链接写错了或已过期。
    </div>
    <p class="nf-path">
      <code>{{ path }}</code>
    </p>
    <n-button type="primary" @click="goHome">回到项目台账</n-button>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const path = computed(() => route.fullPath)

function goHome() {
  router.push('/projects')
}
</script>

<style scoped>
.nf-path {
  margin: var(--pm-gap-8) 0 var(--pm-gap-12);
  font-size: var(--pm-text-body);
  color: var(--pm-ink-faint);
  word-break: break-all;
}
</style>
