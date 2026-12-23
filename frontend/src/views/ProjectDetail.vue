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
          <span v-if="projectMeta.stage" class="stage-pill" :class="`stage-pill--${projectMeta.stage}`">
            <i class="pm-dot" aria-hidden="true" />
            {{ projectMeta.stage }}
          </span>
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
      <n-tab name="docs">需求文档</n-tab>
      <n-tab name="rounds">验收轮次</n-tab>
    </n-tabs>

    <div class="pd-body" :data-tab="tab">
      <div v-if="visited.rounds" v-show="tab === 'rounds'">
        <h3 class="pm-section-title">验收轮次</h3>
        <div v-if="roundsError" class="error-banner" role="alert">
          <span>加载失败：{{ errorText(roundsError) }}</span>
          <n-button size="small" @click="roundsState.run()">重试</n-button>
        </div>
        <div class="table-panel">
        <vxe-table
          ref="roundsTable"
          show-overflow="title"
          :data="rounds"
          :height="roundsHeight"
          :empty-text="roundsEmpty"
        >
          <vxe-column field="round_no" title="轮次" width="80" />
          <vxe-column field="result" title="结论" width="156">
            <template #default="{ row }">
              <span class="result-cell">
                <span class="stage-pill" :class="`stage-pill--${row.result}`">
                  <i class="pm-dot" aria-hidden="true" />
                  {{ row.result }}
                </span>
                <n-tag
                  v-if="row.is_overdue"
                  size="small"
                  type="warning"
                  title="待验收已超过约定时间"
                >
                  已超时
                </n-tag>
              </span>
            </template>
          </vxe-column>
          <vxe-column field="doc_version" title="依据文档版本" width="140" />
          <vxe-column
            field="submitted_at"
            title="提交时间"
            min-width="200"
            :formatter="({ cellValue }) => formatDateTime(cellValue)"
          />
          <vxe-column title="操作" width="180">
            <template #default="{ row }">
              <div class="action-cell">
                <template v-if="row.result === '待验收'">
                  <n-button size="small" @click="openReject(row)">判打回</n-button>
                  <n-button
                    size="small"
                    type="primary"
                    :loading="busyRoundId === row.id"
                    :disabled="busyRoundId === row.id"
                    @click="onPass(row)"
                  >
                    判通过
                  </n-button>
                </template>
                <span v-else class="note note--inline">已出结论</span>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
        </div>
      </div>

      <!-- 首次切到该 Tab 才挂载，之后一直留着（v-show）：
           切回去不重新拉数据、不丢滚动位置与表单草稿 -->
      <div v-if="visited.overview" v-show="tab === 'overview'">
        <OverviewTab :project-id="projectId" @changed="load" />
      </div>

      <div v-if="visited.requirements" v-show="tab === 'requirements'">
        <RequirementsTab :project-id="projectId" />
      </div>

      <div v-if="visited.docs" v-show="tab === 'docs'">
        <DocsTab :project-id="projectId" />
      </div>

    </div>

    <RejectRoundModal
      v-model:show="rejectModal"
      :round="currentRound"
      :assignee-options="assigneeOptions"
      @submitted="reloadAfterVerdict"
    />

  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { severityHint } from '../terms.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import OverviewTab from './tabs/OverviewTab.vue'
import RequirementsTab from './tabs/RequirementsTab.vue'
import DocsTab from './tabs/DocsTab.vue'
import RejectRoundModal from '../components/RejectRoundModal.vue'
import { passConfirmText } from '../roundVerdict.js'

const route = useRoute()
const router = useRouter()
const projectId = computed(() => route.params.id)

/** Tab 写 URL query（?tab=docs）：刷新 / 返回 / 分享链接都能回到同一个 Tab。
 *  没带 query 时默认落在「概览」。
 *  这个页面只管「项目的资料与度量」（概览 / 需求文档 / 验收轮次）；
 *  干活的看板是另一个页面 /board，侧栏只有那一个入口，不再在这里重复。 */
const TAB_KEYS = ['overview', 'requirements', 'docs', 'rounds']

const tab = computed({
  get: () => {
    // 老链接：?tab=followups（快速跟进表格）/ ?tab=board（上一版的看板 tab）
    // 看板现在是独立页面，这两个都归一成默认的「概览」。
    const legacy = { followups: 'overview', board: 'overview' }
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
  docs: false,
  rounds: false,
})
// 直接带 ?tab=xxx 进来时，把当前 Tab 标为已访问
visited.value[tab.value] = true

const projectName = ref('')
/** 头部展示的阶段 / 说明（来自概览接口，失败不影响其他 Tab） */
const projectMeta = ref({ stage: '', description: '' })
const rejectModal = ref(false)
const currentRound = ref(null)
const assigneeOptions = ref([])
const busyRoundId = ref(null)
const roundsState = useAsyncList((signal) =>
  api.projectRounds(projectId.value, { signal })
)
const rounds = computed(() => roundsState.data.value || [])
// 表格高度：行少贴合内容，行多封顶 560 内滚
const roundsHeight = computed(() => tableHeightFor(rounds.value))
// 表格滚动位置：组件重建（离开页面再回来）时恢复。
// 键要带 project_id —— 不同项目是不同的表，位置不能串。
const { tableRef: roundsTable } = useTableScroll(
  rounds,
  computed(() => `project-detail-rounds:${projectId.value}`)
)
const roundsError = computed(() => roundsState.error.value)

const roundsEmpty = computed(() => {
  if (roundsState.loading.value) return '加载中…'
  return '还没有验收轮次。指派研发后，研发在「概览」里点「提交验收」，就会出现在这里。'
})

function goBoard() {
  // 项目与看板一对一：带上 project 参数，打开的是这个项目自己的看板
  router.push({ path: '/board', query: { project: projectId.value } })
}

function openReject(row) {
  currentRound.value = row
  rejectModal.value = true
}

async function onPass(row) {
  if (busyRoundId.value) return
  const ok = await confirm({
    title: '确认判通过？',
    content: passConfirmText(row.round_no),
    positiveText: '判通过',
    type: 'info',
  })
  if (!ok) return
  busyRoundId.value = row.id
  try {
    await api.passRound(row.id)
    notify.success(`第 ${row.round_no} 轮已判通过`)
    reloadAfterVerdict()
  } catch (e) {
    notify.error(e)
  } finally {
    busyRoundId.value = null
  }
}

async function load() {
  await roundsState.run()
}

/** 判打回 / 判通过后：轮次必刷，工单在已打开过时才刷 */
function reloadAfterVerdict() {
  roundsState.run()
}

// 监听 params.id：从项目 A 跳到项目 B 时重拉（Tab 的 visited 保持，数据按新 id 请求）
watch(projectId, (id, old) => {
  if (id === old) return
  reloadAfterVerdict()
  loadProjectName()
})

/** 项目名用于标题与面包屑（顺带把 title 设成「项目名 · 项目详情」） */
async function loadProjectName() {
  try {
    const overview = await api.projectOverview(projectId.value)
    projectName.value = overview?.project?.name || ''
    projectMeta.value = {
      stage: overview?.stage || '',
      description: overview?.project?.description || '',
    }
    document.title = projectName.value
      ? `${projectName.value} · you.zi 研发过程管理`
      : '项目详情 · you.zi 研发过程管理'
  } catch {
    /* 概览接口失败不影响其他 Tab */
  }
}

async function loadAssignees() {
  try {
    // 负责人可以是任意角色（dev / pm / qa / lead），所以取全部成员
    const users = await api.users()
    assigneeOptions.value = users.map((u) => ({ label: u.name, value: u.id }))
  } catch (e) {
    // 负责人下拉拿不到不影响判打回，只是不显示选择器
    console.warn('负责人候选加载失败', e)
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
  roundsState.run()
  loadProjectName()
  loadAssignees()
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
