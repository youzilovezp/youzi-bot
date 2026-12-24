<template>
  <div>
    <!--
      验收轮次是验收人 / PM 的工作台（判通过、判打回、看已超时）。
      研发的活全部在「看板 → 我负责的」里，这一页对他只是干扰。
      后端本来就不允许研发判结论，所以这里根本没必要拉数据。
    -->
    <div v-if="!canReview" class="notice-banner" role="status">
      <span>
        当前账号（{{ meName }}）是研发，没有验收权限。待办见看板「我负责的」。
      </span>
    </div>

    <template v-else>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">验收轮次</h2>
        <p class="pm-page-sub">研发提交后，验收人在这里判「通过」或「打回」。</p>
      </div>
      <div class="pm-page-actions">
        <div class="segmented" role="group" aria-label="验收轮次筛选">
          <button
            type="button"
            class="seg-btn"
            :class="{ 'seg-btn--active': filter === 'pending' }"
            :aria-pressed="filter === 'pending'"
            @click="setFilter('pending')"
          >
            待验收
          </button>
          <button
            type="button"
            class="seg-btn"
            :class="{ 'seg-btn--active': filter === 'all' }"
            :aria-pressed="filter === 'all'"
            @click="setFilter('all')"
          >
            全部轮次
          </button>
        </div>
        <n-button :loading="loading" @click="reload">刷新</n-button>
      </div>
    </header>

    <!-- 接口失败：保留上一次数据 + 可重试入口（原来是 console.error 吞掉，列表变空） -->
    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="note note--inline">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <div class="kpi-strip" aria-label="验收轮次摘要">
      <div class="kpi">
        <span class="kpi-label">全部轮次</span>
        <span class="kpi-value">{{ summary.total }}</span>
        <span class="kpi-sub">待验收 + 已出结论的</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">待验收</span>
        <span class="kpi-value kpi-value--accent">{{ summary.pending }}</span>
        <span class="kpi-sub">等验收人判结论</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">已超时</span>
        <span class="kpi-value" :class="{ 'kpi-value--danger': summary.overdue > 0 }">
          {{ summary.overdue }}
        </span>
        <span class="kpi-sub">超过约定时间还没判</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">已结束</span>
        <span class="kpi-value">{{ summary.closed }}</span>
        <span class="kpi-sub">已通过或已打回</span>
      </div>
    </div>

    <n-spin :show="loading" :delay="SPIN_DELAY_MS">
      <div class="table-panel">
      <vxe-table
        ref="acceptanceTable"
        show-overflow="title"
        :data="rows"
        :height="tableHeight"
        :empty-text="emptyText"
        @cell-click="onCellClick"
      >
        <template #empty>
          <EmptyState
            :title="loading ? '正在加载…' : error ? '加载失败' : filter === 'pending' ? '没有待验收的轮次' : '还没有验收轮次'"
            :description="emptyText"
            :action-label="filter === 'pending' && !loading && !error ? '查看全部轮次' : ''"
            @action="setFilter('all')"
          />
        </template>
        <vxe-column field="round_no" title="轮次" width="64" />
        <vxe-column field="project_name" title="项目" min-width="160">
          <template #default="{ row }">
            <router-link
              class="cell-main project-link"
              :to="`/projects/${row.project_id}`"
              @click.stop
            >
              {{ row.project_name }}
            </router-link>
          </template>
        </vxe-column>
        <vxe-column field="doc_version" title="对照的需求版本" width="110">
          <template #default="{ row }">
            <span class="mono-code">{{ row.doc_version || '—' }}</span>
          </template>
        </vxe-column>
        <vxe-column field="submitted_at" title="提交时间" min-width="150">
          <template #default="{ row }">
            <span class="tabular-nums">{{ formatDateTime(row.submitted_at) }}</span>
          </template>
        </vxe-column>
        <vxe-column field="result" title="结论" width="140">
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
        <vxe-column title="操作" width="188" class-name="action-col">
          <template #default="{ row }">
            <div class="action-cell">
              <template v-if="row.result === '待验收' && canVerdict">
                <n-button
                  size="small"
                  :disabled="busyId === row.id"
                  @click.stop="openReject(row)"
                >
                  判打回
                </n-button>
                <n-button
                  size="small"
                  type="primary"
                  :loading="busyId === row.id"
                  :disabled="busyId === row.id"
                  @click.stop="onPass(row)"
                >
                  判通过
                </n-button>
              </template>
              <span v-else class="note note--inline">{{ row.result === '待验收' ? '等验收人判' : '已出结论' }}</span>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
      </div>
    </n-spin>

    <RejectRoundModal
      v-model:show="rejectModal"
      :round="currentRound"
      :assignee-options="assigneeOptions"
      @submitted="reload"
    />
    </template>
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
import { SPIN_DELAY_MS } from '../utils/spin.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import { passConfirmText } from '../roundVerdict.js'
import RejectRoundModal from '../components/RejectRoundModal.vue'
import EmptyState from '../components/EmptyState.vue'
import { currentUser } from '../auth.js'

const route = useRoute()
const router = useRouter()

// 研发判不了结论（后端也不会答应），菜单里不露、直接敲 URL 也只看到一段说明。
// 「能不能判结论」与「能不能看轮次」是两件事：qa / lead 能判；pm 能看但不能判。
const canVerdict = computed(() => ['qa', 'lead'].includes(currentUser.value?.role))
// 研发进这一页只会看到「去看板干活」的说明，看不到轮次列表 ——
// 后端 assert_can_verdict 只放 qa/lead，而 pm 的角色是「看得到但点不了」，
// 所以研发不该拿到任何轮次数据（避免看见别人的验收排队情况）。
const canReview = computed(() => canVerdict.value)
const meName = computed(() => currentUser.value?.name || '未知')

/** 筛选写进 URL query：刷新 / 后退 / 分享链接都能回到同一个态 */
const filter = computed({
  get: () => (route.query.filter === 'all' ? 'all' : 'pending'),
  set: (v) => router.replace({ query: { ...route.query, filter: v } }),
})

const { data, loading, error, stale, run } = useAsyncList((signal) =>
  api.rounds('all', { signal })
)
const allRows = computed(() => data.value || [])
const rows = computed(() =>
  filter.value === 'pending'
    ? allRows.value.filter((r) => r.result === '待验收')
    : allRows.value
)
const summary = computed(() => ({
  total: allRows.value.length,
  pending: allRows.value.filter((r) => r.result === '待验收').length,
  overdue: allRows.value.filter((r) => r.is_overdue).length,
  closed: allRows.value.filter((r) => r.result !== '待验收').length,
}))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: acceptanceTable } = useTableScroll(rows, 'acceptance')
// 表格高度：行少贴合内容，行多封顶 560 内滚
const tableHeight = computed(() => tableHeightFor(rows.value))

const rejectModal = ref(false)
const currentRound = ref(null)
const busyId = ref(null)
/** 判打回时每条问题可选的负责人候选 */
const assigneeOptions = ref([])

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  if (error.value) return '加载失败，请点上方「重试」'
  return filter.value === 'pending'
    ? '没有待验收的轮次。研发提交验收后会出现在这里。'
    : '还没有任何验收轮次。项目详情页 → 概览 → 指派研发后，由研发点「提交验收」。'
})



function reload() {
  run()
}

function setFilter(v) {
  filter.value = v
}

async function loadAssignees() {
  try {
    // 负责人可以是任意角色（dev / pm / qa / lead），所以取全部成员
    const users = await api.users()
    assigneeOptions.value = users.map((u) => ({ label: u.name, value: u.id }))
  } catch (e) {
    // 负责人候选加载失败不影响判打回，只是不显示选择器
    console.warn('负责人候选加载失败', e)
  }
}

function openReject(row) {
  currentRound.value = row
  rejectModal.value = true
}

/** 行点击进入项目详情（08 §3.1 约定；点操作按钮时为 stop 后的单独路径） */
function onCellClick({ row, column }) {
  if (column?.title === '操作') return
  router.push(`/projects/${row.project_id}`)
}

async function onPass(row) {
  if (busyId.value) return
  const ok = await confirm({
    title: '确认判通过？',
    content: passConfirmText(row.round_no),
    positiveText: '判通过',
    type: 'info',
  })
  if (!ok) return
  busyId.value = row.id
  try {
    await api.passRound(row.id)
    notify.success(`第 ${row.round_no} 轮已判通过`)
    reload()
  } catch (e) {
    notify.error(e)
  } finally {
    busyId.value = null
  }
}

// 数据一次拉全，筛选在本地切换；保留 error 提示监听
watch(error, (e) => {
  if (e) notify.error(e)
})

onMounted(() => {
  if (!canReview.value) return
  run()
  loadAssignees()
})
</script>

<style scoped>
.result-cell {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-6);
}
.note--inline { margin: 0; }
.table-panel :deep(.vxe-body--row) {
  cursor: pointer;
}
.project-link {
  color: var(--pm-ink);
  text-decoration: none;
}
.project-link:hover {
  color: var(--pm-accent);
  text-decoration: underline;
}
.project-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 3px;
}
</style>
