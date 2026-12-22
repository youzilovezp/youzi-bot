<template>
  <!-- 看板工作台：一个看板范围 + 三个视图（概览 / 看板 / 表格）。
       三视图读的是同一批工单，视图与范围都在 URL query 里（可分享、可后退）。 -->
  <div class="bl-page">
    <header class="bl-head">
      <div class="bl-head-top">
        <h2 id="page-title" class="bl-title">看板</h2>
        <n-select
          v-model:value="scopeId"
          size="small"
          class="bl-scope"
          aria-label="看板范围"
          :options="scopeOptions"
        />
        <span class="bl-head-spacer"></span>
        <n-button size="small" :loading="loading" @click="reload">刷新</n-button>
      </div>

      <div class="bl-tabs-row">
        <nav class="bl-tabs" role="tablist" aria-label="看板视图">
          <button
            v-for="t in TABS"
            :key="t.key"
            type="button"
            role="tab"
            class="bl-tab"
            :class="{ 'bl-tab--active': view === t.key }"
            :aria-selected="view === t.key"
            @click="setView(t.key)"
          >
            {{ t.label }}
          </button>
        </nav>
        <p class="bl-crumb">
          <router-link to="/projects">项目</router-link>
          <span aria-hidden="true">/</span>
          <span>{{ scopeLabel }}</span>
        </p>
      </div>
    </header>

    <div class="bl-body">
      <div v-if="error" class="bl-error" role="alert">
        <span>加载失败：{{ errorText(error) }}</span>
        <n-button size="small" @click="reload">重试</n-button>
      </div>

      <p v-else-if="loading && !rows.length" class="bl-state">正在加载看板…</p>

      <BanliOverview v-else-if="view === 'overview'" v-bind="overviewProps" />

      <BanliBoard
        v-else-if="view === 'board'"
        :rows="rows"
        :pending-ids="pendingIds"
        :errors="cardErrors"
        :show-project="scopeId === 'all'"
        @open="openDetail"
        @add="openCreate"
        @advance="advance"
      />

      <BanliTable
        v-else
        :rows="rows"
        :show-project="scopeId === 'all'"
        @open="openDetail"
        @add="openCreate"
      />
    </div>

    <FollowUpModal
      v-model:show="detailOpen"
      :item="currentItem"
      :project-name="currentItem?.project_name || ''"
      @changed="reload"
    />
    <CreateFollowUpModal
      v-model:show="createOpen"
      :default-project-id="createProjectId"
      @created="onCreated"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { FOLLOW_UP_STATUSES, canTransition, runTransition } from '../followUpState.js'
import BanliOverview from '../components/banli/BanliOverview.vue'
import BanliBoard from '../components/banli/BanliBoard.vue'
import BanliTable from '../components/banli/BanliTable.vue'
import FollowUpModal from '../components/FollowUpModal.vue'
import CreateFollowUpModal from '../components/CreateFollowUpModal.vue'

const TABS = [
  { key: 'overview', label: '概览' },
  { key: 'board', label: '看板' },
  { key: 'table', label: '表格' },
]

const route = useRoute()
const router = useRouter()

/** 视图在 URL query 里：/board?view=table & /board?project=<id> 都能直接分享 */
const view = computed(() =>
  TABS.some((t) => t.key === route.query.view) ? route.query.view : 'board',
)

const scopeId = computed({
  get: () => {
    const p = String(route.query.project || '')
    return p || 'all'
  },
  set: (v) => router.replace({ query: { ...route.query, project: v === 'all' ? undefined : v } }),
})

function setView(key) {
  if (view.value === key) return
  router.replace({ query: { ...route.query, view: key } })
}

// ---- 数据：同一看板范围的工单 + 项目列表 + 单项目概览 ----

const rowsList = useAsyncList((signal) =>
  api.followUps(scopeId.value === 'all' ? {} : { project_id: scopeId.value }, { signal }),
)
const projectsList = useAsyncList((signal) => api.projects({ signal }))
const ovList = useAsyncList((signal) =>
  scopeId.value === 'all' ? Promise.resolve(null) : api.projectOverview(scopeId.value, { signal }),
)

const rows = computed(() => rowsList.data.value || [])
const projects = computed(() => projectsList.data.value || [])
const overview = computed(() => ovList.data.value)

const loading = computed(() => rowsList.loading.value || projectsList.loading.value)
const error = computed(
  () => rowsList.error.value || projectsList.error.value || ovList.error.value || null,
)

function reload() {
  rowsList.run()
  projectsList.run()
  ovList.run()
}

onMounted(reload)
watch(scopeId, reload)

const scopeOptions = computed(() => [
  { label: '全部项目', value: 'all' },
  ...projects.value.map((p) => ({ label: p.name, value: p.id })),
])

const scopeLabel = computed(() => {
  if (scopeId.value === 'all') return '全部项目'
  return projects.value.find((p) => p.id === scopeId.value)?.name || '项目'
})

// ---- 概览视图的数据（单项目读 overview 接口；全部项目是项目列表求和） ----

const stats = computed(() => {
  const byStatus = Object.fromEntries(FOLLOW_UP_STATUSES.map((s) => [s, 0]))
  for (const r of rows.value) {
    if (byStatus[r.status] != null) byStatus[r.status] += 1
  }
  return {
    total: rows.value.length,
    closed: byStatus['已关闭'] || 0,
    byStatus,
  }
})

const overviewProps = computed(() => {
  const base = { stats: stats.value }
  if (scopeId.value === 'all') {
    const list = projects.value
    return {
      ...base,
      name: '全部项目',
      createdAt: '',
      pmName: '',
      // 跨项目没有「当前阶段」与「起止时间」这两个单项目口径
      stage: null,
      startDate: null,
      endDate: null,
      description: `跨项目看板：${list.length} 个项目的工单放在一起看。要单项目的起止时间与描述，在上面的范围里选一个项目。`,
      projectCount: list.length,
      health: {
        open_high_severity: list.reduce((n, p) => n + (p.open_high_severity || 0), 0),
        overdue_milestones: list.reduce((n, p) => n + (p.overdue_milestones || 0), 0),
        stay_days: null,
      },
    }
  }
  const ov = overview.value
  return {
    ...base,
    name: ov?.project?.name || scopeLabel.value,
    createdAt: ov?.project?.created_at || '',
    pmName: ov?.project?.pm_name || '',
    stage: ov?.stage || '',
    startDate: ov?.project?.start_date || '',
    endDate: ov?.project?.end_date || '',
    description: ov?.project?.description || '',
    projectCount: null,
    health: ov?.health || null,
  }
})

// ---- 详情弹窗 ----

const detailOpen = ref(false)
const detailRow = ref(null)
const currentItem = computed(
  () => rows.value.find((r) => r.id === detailRow.value?.id) || detailRow.value,
)

function openDetail(item) {
  detailRow.value = item
  detailOpen.value = true
}

// ---- 新建卡片 ----

const createOpen = ref(false)
const createTarget = ref('待处理')

function openCreate(status) {
  createTarget.value = status || '待处理'
  createOpen.value = true
}

const createProjectId = computed(() => (scopeId.value === 'all' ? '' : scopeId.value))

async function onCreated(res) {
  await reload()
  const target = createTarget.value
  if (target && target !== '待处理' && canTransition('待处理', target)) {
    await advance({ id: res.id, status: '待处理', code: res.code, title: res.title }, target)
  } else if (target && target !== '待处理') {
    notify.info(`新卡片先落在「待处理」：「待处理」不能一步到「${target}」`)
  }
}

// ---- 状态推进（拖拽与卡片按钮共用一条命令路径） ----

const pendingIds = ref([])
const cardErrors = ref({})

async function advance(item, target) {
  if (!item || pendingIds.value.includes(item.id)) return
  pendingIds.value = [...pendingIds.value, item.id]
  try {
    await runTransition(item.status, target, api, item.id)
    if (cardErrors.value[item.id]) {
      const next = { ...cardErrors.value }
      delete next[item.id]
      cardErrors.value = next
    }
    notify.success(`${item.code || item.title} → ${target}`)
    await reload()
  } catch (e) {
    cardErrors.value = { ...cardErrors.value, [item.id]: errorText(e) }
    notify.error(e)
  } finally {
    pendingIds.value = pendingIds.value.filter((x) => x !== item.id)
  }
}
</script>
