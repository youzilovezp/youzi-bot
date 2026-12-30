<template>
  <div>
    <header class="yz-page-head">
      <div class="yz-page-head__main">
        <h2 id="page-title" class="yz-page-head__title">度量</h2>
        <p class="yz-page-head__sub">
          {{
            tab === 'requirements'
              ? '需求从创建到完成用了多久、测试打回了几次，所有成员可见。'
              : tab === 'team'
                ? '团队层面的验收效率：一次通过率、平均轮次、返工率。需要验收权限。'
                : '团队当前工单的完成、到期与响应时效，所有成员可见。'
          }}
        </p>
      </div>
    </header>

    <!--
      页签项由 items 数组按权限过滤后传给 YzTabs：
      团队层只给 pm / qa / lead（后端 can_view_team_metrics）。
      其他人不看到这个页签 —— 不是隐藏按钮，是根本不出现这个入口，
      所以不能靠 v-if 藏一个 trigger，得从 items 里不传。
    -->
    <YzTabs
      :model-value="tab"
      :items="tabItems"
      class="metrics-tabs"
      aria-label="度量页签"
      @update:model-value="setTab"
    />

    <div class="metrics-body">
      <!-- 三份数据各算各的：需求按「需求」聚合（处理时长/打回），
           快速跟进按工单聚合（到期/逾期/响应时效），
           团队按「验收轮次」聚合（一次通过率、平均轮次、返工率）。
           页签分开，不混在一页。 -->
      <RequirementMetrics v-if="tab === 'requirements'" />
      <FollowUpMetrics v-else-if="tab === 'followups'" />
      <TeamMetrics v-else-if="tab === 'team'" />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RequirementMetrics from '../components/metrics/RequirementMetrics.vue'
import FollowUpMetrics from '../components/metrics/FollowUpMetrics.vue'
import TeamMetrics from '../components/metrics/TeamMetrics.vue'
import YzTabs from '../components/ui/YzTabs.vue'
import { currentUser } from '../auth.js'
import { canSeeTeamMetrics } from '../menuMatrix.js'

const route = useRoute()
const router = useRouter()

const BASE_TABS = ['requirements', 'followups']
/** 团队层要角色权限（产品 / 管理员）：没有权限的账号连页签都不出现。
 *  管理员标记不解锁它 —— 后端 can_view_team_metrics 只看 role。 */
const canTeam = computed(() => canSeeTeamMetrics(currentUser.value?.role, Boolean(currentUser.value?.is_admin)))
const ALL_TABS = computed(() => (canTeam.value ? [...BASE_TABS, 'team'] : BASE_TABS))

const TAB_LABELS = { requirements: '需求', followups: '快速跟进', team: '团队' }
/** YzTabs 吃 items 数组：权限过滤发生在这里，页签文字不写死在模板里。 */
const tabItems = computed(() => ALL_TABS.value.map((value) => ({ value, label: TAB_LABELS[value] })))

/** Tab 写 URL query（?tab=followups）：刷新 / 返回 / 分享链接都能回到同一个 Tab。 */
const tab = computed({
  get: () => (ALL_TABS.value.includes(route.query.tab) ? route.query.tab : 'requirements'),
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
/* 页签外观（列表下边线、激活指示条）由 app.css 的 .yz-tabs 提供，
   这里只管内容区与页签之间的呼吸。 */
.metrics-body {
  margin-top: 1rem;
}
</style>
