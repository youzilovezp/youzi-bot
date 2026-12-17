<template>
  <n-config-provider>
    <n-message-provider>
      <n-layout has-sider style="height: 100vh">
        <n-layout-sider width="200" bordered>
          <div class="brand">研发过程管理</div>
          <n-menu :options="menuOptions" :value="activeKey" @update:value="onMenu" />
        </n-layout-sider>
        <n-layout-content content-style="padding: 16px; overflow: auto">
          <router-view />
        </n-layout-content>
      </n-layout>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup>
/**
 * 主导航 5 入口（docs/06-ui-reference.md 第 2 节）：
 * 项目 / 验收 / 快速跟进 / 度量 / 设置
 * 注：验收入口聚合在项目详情里，这里保留独立入口便于「待我验收」筛选。
 */
import { computed, h } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const menuOptions = [
  { label: '项目', key: '/projects' },
  { label: '验收', key: '/acceptance' },
  { label: '快速跟进', key: '/follow-ups' },
  { label: '度量', key: '/metrics' },
  { label: '设置', key: '/settings' },
]

const activeKey = computed(() => {
  const p = route.path
  if (p.startsWith('/projects')) return '/projects'
  if (p.startsWith('/acceptance')) return '/acceptance'
  if (p.startsWith('/follow-ups')) return '/follow-ups'
  if (p.startsWith('/metrics')) return '/metrics'
  return '/settings'
})

function onMenu(key) {
  router.push(key)
}
</script>

<style>
body {
  margin: 0;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
.brand {
  padding: 14px 16px;
  font-weight: 600;
  border-bottom: 1px solid #eee;
}
.note {
  font-size: 12px;
  color: #888;
  margin-bottom: 8px;
}
</style>
