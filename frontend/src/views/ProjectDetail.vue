<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <!-- 面包屑 + 项目名：原来只写「项目详情」，用户看不出这是哪个项目（评估鸿沟） -->
        <n-breadcrumb class="pd-crumb">
          <n-breadcrumb-item @click="goProjects" style="cursor: pointer">项目</n-breadcrumb-item>
          <n-breadcrumb-item>{{ projectName || projectId }}</n-breadcrumb-item>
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
        <n-button @click="goProjects">返回项目列表</n-button>
      </div>
    </header>

    <n-tabs :value="tab" class="pd-tabs" @update:value="setTab">
      <n-tab name="overview">概览</n-tab>
      <n-tab name="docs">需求文档</n-tab>
      <n-tab name="rounds">验收轮次</n-tab>
      <n-tab name="followups">快速跟进</n-tab>
      <n-tab name="progress">进展流水</n-tab>
    </n-tabs>

    <div class="pd-body" :data-tab="tab">
      <div v-if="visited.rounds" v-show="tab === 'rounds'">
        <h3 class="pm-section-title">验收轮次</h3>
        <div v-if="roundsError" class="retry-bar" role="alert">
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
          <vxe-column title="测试次数" width="180">
            <template #default="{ row }">
              <span class="tabular-nums">{{ row.test_counts?.total ?? 0 }} 次</span>
              <span v-if="countsText(row)" class="note" style="margin: 0">
                （{{ countsText(row) }}）
              </span>
            </template>
          </vxe-column>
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
                <span v-else class="note" style="margin: 0">已出结论</span>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
        </div>
      </div>

      <!-- 测试执行记录（「测试了几次」的执行口径，docs/01 3.4） -->
      <div v-if="visited.rounds" v-show="tab === 'rounds'" class="pd-section">
        <h3 class="pm-section-title">测试执行记录</h3>
        <TestRunsTab :project-id="projectId" :rounds="rounds" @changed="reloadRounds" />
      </div>

      <div v-if="visited.followups" v-show="tab === 'followups'">
        <div class="pd-section-head">
          <h3 class="pm-section-title">快速跟进</h3>
          <n-button size="small" type="primary" @click="createFollowUpOpen = true">
            新建工单
          </n-button>
        </div>
        <div v-if="followUpsError" class="retry-bar" role="alert">
          <span>加载失败：{{ errorText(followUpsError) }}</span>
          <n-button size="small" @click="followUpsState.run()">重试</n-button>
        </div>
        <div class="table-panel">
        <vxe-table
          ref="followUpsTable"
          show-overflow="title"
          :data="followUps"
          :height="followUpsHeight"
          :empty-text="followUpsEmpty"
          @cell-click="onFollowUpCellClick"
        >
          <vxe-column field="title" title="标题" min-width="220" />
          <vxe-column field="severity" title="严重度" width="96">
            <template #default="{ row }">
              <span
              class="prio-badge"
              :class="`pm-prio--${row.severity || 'P3'}`"
              :title="severityHint(row.severity)"
            >
                {{ row.severity || '—' }}
              </span>
            </template>
          </vxe-column>
          <vxe-column field="status" title="状态" width="118">
            <template #default="{ row }">
              <span class="stage-pill" :class="`stage-pill--${row.status}`">
                <i class="pm-dot" aria-hidden="true" />
                {{ row.status }}
              </span>
            </template>
          </vxe-column>
          <vxe-column field="responsibility" title="该谁负责" width="88">
            <template #default="{ row }">{{ row.responsibility || '—' }}</template>
          </vxe-column>
          <vxe-column field="reopen_count" title="被退回过几次" width="132">
            <template #default="{ row }">
              <span class="tabular-nums">{{ row.reopen_count ?? 0 }}</span>
            </template>
          </vxe-column>
          <vxe-column title="操作" width="240">
            <template #default="{ row }">
              <div class="action-cell">
                <n-button
                  v-if="row.status === '待处理'"
                  size="small"
                  :loading="busyFollowUpId === row.id"
                  :disabled="busyFollowUpId === row.id"
                  @click="startFollowUp(row)"
                >
                  开始处理
                </n-button>
                <n-button
                  v-if="row.status === '处理中'"
                  size="small"
                  :loading="busyFollowUpId === row.id"
                  :disabled="busyFollowUpId === row.id"
                  @click="resolve(row)"
                >
                  提交复验
                </n-button>
                <template v-if="row.status === '待确认'">
                  <n-button
                    size="small"
                    type="primary"
                    :loading="busyFollowUpId === row.id"
                    :disabled="busyFollowUpId === row.id"
                    @click="verify(row, true)"
                  >
                    通过
                  </n-button>
                  <n-button
                    size="small"
                    :disabled="busyFollowUpId === row.id"
                    @click="verify(row, false)"
                  >
                    不通过
                  </n-button>
                </template>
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

      <div v-if="visited.docs" v-show="tab === 'docs'">
        <DocsTab :project-id="projectId" />
      </div>

      <div v-if="visited.progress" v-show="tab === 'progress'">
        <ProgressTab :project-id="projectId" />
      </div>
    </div>

    <RejectRoundModal
      v-model:show="rejectModal"
      :round="currentRound"
      :assignee-options="assigneeOptions"
      @submitted="reloadAfterVerdict"
    />

    <!-- 工单详情弹窗：点表格行打开（操作列除外） -->
    <FollowUpModal
      v-model:show="followUpModal"
      :item="currentFollowUp"
      :project-name="currentFollowUp?.project_name || projectName"
      @changed="onFollowUpChanged"
    />
    <CreateFollowUpModal
      v-model:show="createFollowUpOpen"
      :default-project-id="projectId"
      @created="onFollowUpCreated"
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
import DocsTab from './tabs/DocsTab.vue'
import ProgressTab from './tabs/ProgressTab.vue'
import TestRunsTab from './tabs/TestRunsTab.vue'
import RejectRoundModal from '../components/RejectRoundModal.vue'
import FollowUpModal from '../components/FollowUpModal.vue'
import CreateFollowUpModal from '../components/CreateFollowUpModal.vue'
import { runTransition } from '../followUpState.js'
import { passConfirmText } from '../roundVerdict.js'

const route = useRoute()
const router = useRouter()
const projectId = computed(() => route.params.id)

/** Tab 写 URL query（?tab=docs）：刷新 / 返回 / 分享链接都能回到同一个 Tab。
 *  没带 query 时默认落在「概览」—— 详情页的第一眼应该回答「这个项目是什么、
 *  现在什么阶段、卡在哪」，而不是一上来只看到一张轮次表。 */
const tab = computed({
  get: () => {
    const t = route.query.tab
    return ['overview', 'docs', 'rounds', 'followups', 'progress'].includes(t)
      ? t
      : 'overview'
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
  docs: false,
  rounds: false,
  followups: false,
  progress: false,
})
// 直接带 ?tab=xxx 进来时（含默认的 overview），把当前 Tab 标为已访问
visited.value[tab.value] = true

const projectName = ref('')
/** 头部展示的阶段 / 说明（来自概览接口，失败不影响其他 Tab） */
const projectMeta = ref({ stage: '', description: '' })
const rejectModal = ref(false)
const currentRound = ref(null)
const assigneeOptions = ref([])
const busyRoundId = ref(null)
const busyFollowUpId = ref(null)
/** 工单详情弹窗：打开哪一条 */
const followUpModal = ref(false)
const currentFollowUp = ref(null)
/** 新建工单弹窗 */
const createFollowUpOpen = ref(false)

const roundsState = useAsyncList((signal) =>
  api.projectRounds(projectId.value, { signal })
)
const followUpsState = useAsyncList((signal) =>
  api.followUps({ project_id: projectId.value }, { signal })
)

const rounds = computed(() => roundsState.data.value || [])
const followUps = computed(() => followUpsState.data.value || [])
// 表格高度：行少贴合内容，行多封顶 560 内滚
const roundsHeight = computed(() => tableHeightFor(rounds.value))
const followUpsHeight = computed(() => tableHeightFor(followUps.value))
// 表格滚动位置：组件重建（离开页面再回来）时恢复。
// 键要带 project_id —— 不同项目是不同的表，位置不能串。
const { tableRef: roundsTable } = useTableScroll(
  rounds,
  computed(() => `project-detail-rounds:${projectId.value}`)
)
const { tableRef: followUpsTable } = useTableScroll(
  followUps,
  computed(() => `project-detail-followups:${projectId.value}`)
)
const roundsError = computed(() => roundsState.error.value)
const followUpsError = computed(() => followUpsState.error.value)

const roundsEmpty = computed(() => {
  if (roundsState.loading.value) return '加载中…'
  return '还没有验收轮次。指派研发后，研发在「概览」里点「提交验收」，就会出现在这里。'
})
const followUpsEmpty = computed(() => {
  if (followUpsState.loading.value) return '加载中…'
  return '这个项目还没有跟进工单。可点右上角「新建工单」，验收判打回时也会自动生成。'
})

function goProjects() {
  router.push('/projects')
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

async function startFollowUp(row) {
  await runFollowUp(row, '处理中')
}

async function resolve(row) {
  await runFollowUp(row, '待确认')
}

async function verify(row, passed) {
  await runFollowUp(row, passed ? '已关闭' : '处理中')
}

async function runFollowUp(row, target) {
  if (busyFollowUpId.value) return
  busyFollowUpId.value = row.id
  try {
    // 走共享状态机（与看板、弹窗同一份转移表）
    await runTransition(row.status, target, api, row.id)
    notify.success(`已更新为「${target}」`)
    load()
  } catch (e) {
    // 非法转移（如 待处理 → 已关闭）由服务端 409 拒绝，这里只提示并回滚视图
    notify.error(e)
  } finally {
    busyFollowUpId.value = null
  }
}

/** 点工单行打开详情弹窗（操作列点按钮不打开） */
function onFollowUpCellClick({ row, column }) {
  if (column?.title === '操作') return
  currentFollowUp.value = row
  followUpModal.value = true
}

/** 弹窗里执行动作后同步 currentFollowUp 并刷新本项目工单 */
async function onFollowUpChanged(target) {
  if (currentFollowUp.value && target) {
    currentFollowUp.value = { ...currentFollowUp.value, status: target }
  }
  await load()
  if (!currentFollowUp.value) return
  const updated = followUps.value.find((r) => r.id === currentFollowUp.value.id)
  if (updated) {
    currentFollowUp.value = updated
  } else {
    followUpModal.value = false
    currentFollowUp.value = null
  }
}

/** 新建工单成功后刷新本项目工单，并打开新工单详情 */
async function onFollowUpCreated(res) {
  await followUpsState.run()
  const created = followUps.value.find((r) => r.id === res?.follow_up_id)
  if (created) {
    currentFollowUp.value = created
    followUpModal.value = true
  }
}

async function load() {
  await Promise.all([roundsState.run(), followUpsState.run()])
}

/** 判打回 / 判通过后：轮次必刷，工单在已打开过时才刷 */
function reloadAfterVerdict() {
  roundsState.run()
  if (visited.value.followups) followUpsState.run()
}

/** 登记测试执行后：刷新轮次（每行的「测试次数」要变） */
function reloadRounds() {
  roundsState.run()
}

/** 每轮的测试次数明细文案：如「自测 2 / 自动化 1」 */
function countsText(row) {
  const by = row.test_counts?.by_type || {}
  return Object.entries(by)
    .map(([t, n]) => `${t} ${n}`)
    .join(' / ')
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
  // 首次打开 Tab 才拉数据（避免没看过的 Tab 先打一次空请求）
  if (v === 'followups' && !followUpsState.data.value) followUpsState.run()
})

onMounted(() => {
  // 默认落在概览时也把 tab 写进 URL（replace，不增加历史记录）：
  // 刷新 / 复制链接能回到同一个 Tab，点当前 Tab 也有 tab 参数可分享。
  if (!route.query.tab) {
    router.replace({ query: { ...route.query, tab: tab.value } })
  }
  roundsState.run()
  if (tab.value === 'followups') followUpsState.run()
  loadProjectName()
  loadAssignees()
})
</script>

<style scoped>
.pd-crumb {
  margin-bottom: var(--pm-gap-8);
  font-size: var(--pm-text-caption);
}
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
