<template>
  <div>
    <header class="yz-page-head">
      <div class="yz-page-head__main">
        <!-- 面包屑 + 项目名：原来只写「项目详情」，用户看不出这是哪个项目（评估鸿沟） -->
        <nav class="pd-crumb" aria-label="面包屑">
          <ol class="pd-crumb__list">
            <li>
              <router-link class="crumb-link" to="/projects">项目</router-link>
            </li>
            <li aria-current="page">{{ projectName || '项目详情' }}</li>
          </ol>
        </nav>
        <div class="pd-title-row">
          <h2 id="page-title" class="yz-page-head__title">{{ projectName || '项目详情' }}</h2>
        </div>
        <p v-if="projectMeta.description" class="pd-desc">{{ projectMeta.description }}</p>
      </div>
      <div class="yz-page-head__actions">
        <YzButton @click="goBoard">打开看板</YzButton>
      </div>
    </header>

    <YzTabs
      :model-value="tab"
      :items="tabItems"
      aria-label="项目详情页签"
      class="pd-tabs"
      @update:model-value="setTab"
    />

    <div class="pd-body" :data-tab="tab">
      <!-- 首次切到该 Tab 才挂载，之后一直留着（v-show）：
           切回去不重新拉数据、不丢滚动位置与表单草稿 -->
      <div v-if="visited.overview" v-show="tab === 'overview'">
        <OverviewTab :project-id="projectId" @changed="loadProjectName" />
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
import YzButton from '../components/ui/YzButton.vue'
import YzTabs from '../components/ui/YzTabs.vue'

const route = useRoute()
const router = useRouter()
const projectId = computed(() => route.params.id)

/** Tab 写 URL query（?tab=docs）：刷新 / 返回 / 分享链接都能回到同一个 Tab。
 *  没带 query 时默认落在「概览」。
 *  这个页面只管项目的资料与需求（概览 / 需求）；
 *  干活的看板是另一个页面 /board，侧栏只有那一个入口，不再在这里重复。 */
const TAB_KEYS = ['overview', 'requirements']

const tabItems = [
  { value: 'overview', label: '概览' },
  { value: 'requirements', label: '需求' },
]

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
  margin-bottom: 0.5rem;
  font-size: var(--yz-text-caption);
}
.pd-crumb__list {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  margin: 0;
  padding: 0;
  list-style: none;
  color: var(--yz-ink-ghost);
}
/* 分隔符是纯装饰：读屏念「项目 项目详情」就够了，不该多念一个符号 */
.pd-crumb__list > li + li::before {
  content: '/';
  margin-right: 0.375rem;
  color: var(--yz-ink-ghost);
}
.crumb-link {
  color: var(--yz-ink-ghost);
  text-decoration: none;
}
.crumb-link:hover {
  color: var(--yz-accent);
  text-decoration: underline;
}
.crumb-link:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: var(--yz-radius-control);
}
.pd-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.625rem;
}
.pd-desc {
  margin: 0.375rem 0 0;
  font-size: var(--yz-text-body);
  line-height: 1.6;
  color: var(--yz-ink-faint);
  max-width: 72ch;
}
.pd-body {
  margin-top: 1rem;
}
</style>
