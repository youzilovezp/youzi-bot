<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">度量</h2>
        <p class="pm-page-sub">
          {{
            tab === 'requirements'
              ? '需求从创建到完成用了多久、测试打回了几次，所有成员可见。'
              : '团队当前工单的完成、到期与响应时效，所有成员可见。'
          }}
        </p>
      </div>
    </header>

    <n-tabs :value="tab" class="metrics-tabs" @update:value="setTab">
      <n-tab name="requirements">需求</n-tab>
      <n-tab name="followups">快速跟进</n-tab>
    </n-tabs>

    <div class="metrics-body">
      <!-- 两份数据各算各的：需求按「需求」聚合（处理时长/打回），
           快速跟进按工单聚合（到期/逾期/响应时效）。页签分开，不混在一页。 -->
      <RequirementMetrics v-if="tab === 'requirements'" />
      <FollowUpMetrics v-else />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RequirementMetrics from '../components/metrics/RequirementMetrics.vue'
import FollowUpMetrics from '../components/metrics/FollowUpMetrics.vue'

const route = useRoute()
const router = useRouter()

const TAB_KEYS = ['requirements', 'followups']

/** Tab 写 URL query（?tab=followups）：刷新 / 返回 / 分享链接都能回到同一个 Tab。 */
const tab = computed({
  get: () => (TAB_KEYS.includes(route.query.tab) ? route.query.tab : 'requirements'),
  set: (v) => router.replace({ query: { ...route.query, tab: v } }),
})

function setTab(v) {
  tab.value = v
}

onMounted(() => {
  if (!route.query.tab || route.query.tab !== tab.value) {
    router.replace({ query: { ...route.query, tab: tab.value } })
  }
})
</script>

<style scoped>
.metrics-tabs :deep(.n-tabs-nav) {
  border-bottom: 1px solid var(--pm-line);
}
.metrics-tabs :deep(.n-tabs-tab) {
  padding-bottom: var(--pm-gap-10);
  font-weight: 500;
}
.metrics-tabs :deep(.n-tabs-tab--active) {
  font-weight: 600;
}
.metrics-body {
  margin-top: var(--pm-gap-16);
}
</style>
