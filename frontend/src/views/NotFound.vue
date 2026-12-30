<template>
  <!-- catch-all 路由（router.js 末尾）：坏链接 / 过期书签落在这里。
       之前没有兜底路由：内容区是空壳，侧栏高亮兜到「设置」，
       用户既不知道发生了什么，也会被引到一个无关页面（A4）。 -->
  <div class="nf-page">
    <div class="yz-card nf-card">
      <div class="nf-icon" aria-hidden="true">
        <CircleHelp :size="20" />
      </div>
      <h2 id="page-title" class="nf-title">页面不存在</h2>
      <p class="nf-desc">这个地址没有对应的页面，可能是链接写错了或已过期。</p>
      <p class="nf-path">
        <code>{{ path }}</code>
      </p>
      <YzButton variant="primary" size="lg" @click="goHome">回到看板</YzButton>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CircleHelp } from '@lucide/vue'
import YzButton from '../components/ui/YzButton.vue'

const route = useRoute()
const router = useRouter()

const path = computed(() => route.fullPath)

function goHome() {
  router.push('/board')
}
</script>

<style scoped>
/* 404 是「没有数据的画面」：居中一张卡，背后有一层品牌光
 * —— 坏链接时用户看到的第一眼就该是「这是 you.zi」，而不是一片白。
 * 用 ambient（页面顶部那束淡光）而不是完整品牌面：完整品牌面是不透明的
 * 深蓝渐变，整屏铺上去太重，页面读起来像坏了。 */
.nf-page {
  position: relative;
  display: flex;
  justify-content: center;
  padding-top: 2rem;
  min-height: 100%;
  background-image: var(--yz-ambient);
  background-repeat: no-repeat;
}
/* 卡压一层更实的底：品牌光是透的，卡片后面的内容不能透上来 */
.nf-card {
  background-color: var(--yz-card);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  max-width: 30rem;
  width: 100%;
  padding: 2.5rem 1.5rem;
  text-align: center;
}
.nf-icon {
  display: grid;
  place-items: center;
  width: 2.75rem;
  height: 2.75rem;
  border-radius: var(--yz-radius-card);
  background: var(--yz-well);
  color: var(--yz-ink-faint);
}
.nf-title {
  margin: 0.25rem 0 0;
  font-size: var(--yz-text-page);
  font-weight: 600;
}
.nf-desc {
  margin: 0;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-sm);
  line-height: 1.5;
}
.nf-path {
  margin: 0.5rem 0 1rem;
  padding: 0.375rem 0.625rem;
  max-width: 100%;
  border-radius: var(--yz-radius-control);
  background: var(--yz-panel);
  border: 1px solid var(--yz-line);
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-faint);
  word-break: break-all;
}
</style>
