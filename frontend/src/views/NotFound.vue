<template>
  <!-- catch-all 路由（router.js 末尾）：坏链接 / 过期书签落在这里。
       之前没有兜底路由：内容区是空壳，侧栏高亮兜到「设置」，
       用户既不知道发生了什么，也会被引到一个无关页面（A4）。 -->
  <div class="nf-page">
    <div class="pm-card empty-state nf-card">
      <div class="empty-state-icon nf-icon" aria-hidden="true">
        <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="10" cy="10" r="7" />
          <path d="M7.6 7.6a2.5 2.5 0 0 1 4.8 1c0 1.6-2.4 1.8-2.4 3.4" />
          <path d="M10 14.6v.2" />
        </svg>
      </div>
      <h2 id="page-title" class="nf-title">页面不存在</h2>
      <p class="empty-state-desc">这个地址没有对应的页面，可能是链接写错了或已过期。</p>
      <p class="nf-path">
        <code>{{ path }}</code>
      </p>
      <n-button type="primary" @click="goHome">回到项目台账</n-button>
    </div>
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
.nf-page {
  display: flex;
  justify-content: center;
  padding-top: var(--pm-gap-32);
}
.nf-card {
  max-width: 480px;
  width: 100%;
}
.nf-title {
  margin: 0;
  font-size: var(--pm-text-page);
  font-weight: 600;
}
.nf-path {
  margin: var(--pm-gap-8) 0 var(--pm-gap-16);
  padding: 6px 10px;
  border-radius: var(--pm-radius);
  background: var(--pm-surface);
  border: 1px solid var(--pm-line);
  font-family: var(--pm-font-mono);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-faint);
  word-break: break-all;
}
</style>
