<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <!-- 面包屑 + 项目名：原来只写「项目详情」，用户看不出这是哪个项目（评估鸿沟） -->
        <n-breadcrumb class="pd-crumb">
          <n-breadcrumb-item>
            <router-link class="crumb-link" to="/projects">项目</router-link>
          </n-breadcrumb-item>
          <n-breadcrumb-item>{{ projectName || '项目详情' }}</n-breadcrumb-item>
        </n-breadcrumb>
        <div class="pd-title-row">
          <h2 id="page-title">{{ projectName || '项目详情' }}</h2>
        </div>
        <p v-if="projectMeta.description" class="pd-desc">{{ projectMeta.description }}</p>
      </div>
      <div class="pm-page-actions">
        <n-button @click="goBoard">打开看板</n-button>
      </div>
    </header>

    <n-tabs :value="tab" class="pd-tabs" @update:value="setTab">
      <n-tab name="overview">概览</n-tab>
      <n-tab name="requirements">需求</n-tab>
    </n-tabs>

    <div class="pd-body" :data-tab="tab">
      <!-- 首次切到该 Tab 才挂载，之后一直留着（v-show）：
           切回去不重新拉数据、不丢滚动位置与表单草稿 -->
      <div v-if="visited.overview" v-show="tab === 'overview'">
        <OverviewTab :project-id="projectId" @changed="load" />
      </div>

      <div v-if="visited.requirements" v-show="tab === 'requirements'">
        <RequirementsTab :project-id="projectId" />
      </div>

    </div>

  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import OverviewTab from './tabs/OverviewTab.vue'
import RequirementsTab from './tabs/RequirementsTab.vue'

const route = useRoute()
const router = useRouter()
const projectId = computed(() => route.params.id)

/** Tab 写 URL query（?tab=docs）：刷新 / 返回 / 分享链接都能回到同一个 Tab。
 *  没带 query 时默认落在「概览」。
 *  这个页面只管项目的资料与需求（概览 / 需求）；
 *  干活的看板是另一个页面 /board，侧栏只有那一个入口，不再在这里重复。 */
const TAB_KEYS = ['overview', 'requirements']

const tab = computed({
  get: () => {
    // 老链接：?tab=followups / ?tab=board → 概览；
    // ?tab=docs（旧的「需求文档」Tab）→ 需求 Tab（文档已作为需求的一对一字段维护在「需求」里）。
    const legacy = {
      followups: 'overview',
      board: 'overview',
      docs: 'requirements',
      requirement_docs: 'requirements',
      rounds: 'overview',   // 「验收轮次」Tab 已移除（用户 2026-12-23 要求）
      acceptance: 'overview',
    }
    const raw = legacy[route.query.tab] || route.query.tab
    return TAB_KEYS.includes(raw) ? raw : 'overview'
  },
  set: (v) => router.replace({ query: { ...route.query, tab: v } }),
})

function setTab(v) {
  visited[v] = true
  tab.value = v
}

/** 记录哪些 Tab 已经打开过（首次打开才挂载，之后用 v-show 保留状态） */
const visited = ref({
  overview: false,
  requirements: false,
})
// 直接带 ?tab=xxx 进来时，把当前 Tab 标为已访问
visited.value[tab.value] = true

const projectName = ref('')
const projectMeta = ref({ description: '' })
function goBoard() {
  // 项目与看板一对一：带上 project 参数，打开的是这个项目自己的看板
  router.push({ path: '/board', query: { project: projectId.value } })
}

// 监听 params.id：从项目 A 跳到项目 B 时重拉（Tab 的 visited 保持，数据按新 id 请求）
watch(projectId, (id, old) => {
  if (id === old) return
  loadProjectName()
})

/** 项目名用于标题与面包屑（顺带把 title 设成「项目名 · 项目详情」） */
async function loadProjectName() {
  try {
    const overview = await api.projectOverview(projectId.value)
    projectName.value = overview?.project?.name || ''
    projectMeta.value = {
      description: overview?.project?.description || '',
    }
    document.title = projectName.value
      ? `${projectName.value} · you.zi 研发过程管理`
      : '项目详情 · you.zi 研发过程管理'
  } catch {
    /* 概览接口失败不影响其他 Tab */
  }
}

// 路由参数变化（从项目 A 跳到项目 B）时全部重拉
watch(tab, (v) => {
  visited.value[v] = true
})

onMounted(() => {
  // 把 tab 写进 URL（replace，不增加历史记录）：刷新 / 复制链接能回到同一个
  // Tab，也顺手把老的 ?tab=followups / ?tab=board 归一掉。
  if (!route.query.tab || route.query.tab !== tab.value) {
    router.replace({ query: { ...route.query, tab: tab.value } })
  }
  loadProjectName()
})
</script>

<style scoped>
.pd-crumb {
  margin-bottom: var(--pm-gap-8);
  font-size: var(--pm-text-caption);
}
.crumb-link {
  color: var(--pm-ink-ghost);
  text-decoration: none;
}
.crumb-link:hover {
  color: var(--pm-accent);
  text-decoration: underline;
}
.crumb-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 2px;
}
.note--inline { margin: 0; }
.pd-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-10);
}
.pd-title-row h2 {
  margin: 0;
}
.pd-desc {
  margin: var(--pm-gap-6) 0 0;
  font-size: var(--pm-text-body);
  line-height: 1.6;
  color: var(--pm-ink-faint);
  max-width: 72ch;
}
.pd-tabs :deep(.n-tabs-nav) {
  border-bottom: 1px solid var(--pm-line);
}
.pd-tabs :deep(.n-tabs-tab) {
  padding-bottom: var(--pm-gap-10);
  font-weight: 500;
}
.pd-tabs :deep(.n-tabs-tab--active) {
  font-weight: 600;
}
.pd-body {
  margin-top: var(--pm-gap-16);
}
.pd-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-12);
}
.pd-section-head .pm-section-title {
  margin: 0;
}
.pd-section {
  margin-top: var(--pm-gap-24);
  padding-top: var(--pm-gap-20);
  border-top: 1px solid var(--pm-line-soft);
}
.result-cell {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.prio-badge {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: var(--pm-text-micro);
  font-weight: 600;
  line-height: 1;
}
</style>
