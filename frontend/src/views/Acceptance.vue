<template>
  <div>
    <!--
      验收轮次是验收人 / 产品 / 管理员的工作台（判通过、判打回、看已超时）。
      研发的活全部在「看板 → 我负责的」里，这一页对他只是干扰。
      后端本来就不允许研发判结论，所以这里根本没必要拉数据。
    -->
    <div v-if="!canReview" class="yz-banner yz-banner--info" role="status">
      <span>
        当前账号（{{ meName }}）是研发，没有验收权限。待办见看板「我负责的」。
      </span>
    </div>

    <template v-else>
      <header class="yz-page-head">
        <div class="yz-page-head__main">
          <h2 id="page-title" class="yz-page-head__title">验收</h2>
          <p class="yz-page-head__sub">研发提交后，验收人在这里判「通过」或「打回」。</p>
        </div>
        <div class="yz-page-head__actions">
          <div class="yz-segment" role="group" aria-label="验收轮次筛选">
            <button
              type="button"
              class="yz-segment__btn"
              :aria-pressed="filter === 'pending'"
              @click="setFilter('pending')"
            >
              待验收
            </button>
            <button
              type="button"
              class="yz-segment__btn"
              :aria-pressed="filter === 'all'"
              @click="setFilter('all')"
            >
              全部轮次
            </button>
          </div>
          <YzButton :loading="loading" @click="reload">刷新</YzButton>
        </div>
      </header>

      <!-- 接口失败：保留上一次数据 + 可重试入口（原来是 console.error 吞掉，列表变空） -->
      <div v-if="error" class="yz-banner yz-banner--error" role="alert">
        <span>加载失败：{{ errorText(error) }}</span>
        <span v-if="stale" class="yz-note yz-note--inline">（当前显示的是上一次的数据）</span>
        <YzButton size="sm" @click="reload">重试</YzButton>
      </div>

      <div class="yz-kpi-strip" aria-label="验收轮次摘要">
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">全部轮次</span>
          <span class="yz-kpi__value">{{ summary.total }}</span>
          <span class="yz-kpi__sub">待验收 + 已出结论的</span>
        </div>
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">待验收</span>
          <span class="yz-kpi__value yz-kpi__value--accent">{{ summary.pending }}</span>
          <span class="yz-kpi__sub">等验收人判结论</span>
        </div>
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">已超时</span>
          <span class="yz-kpi__value" :class="{ 'yz-kpi__value--danger': summary.overdue > 0 }">
            {{ summary.overdue }}
          </span>
          <span class="yz-kpi__sub">超过约定时间还没判</span>
        </div>
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">已结束</span>
          <span class="yz-kpi__value">{{ summary.closed }}</span>
          <span class="yz-kpi__sub">已通过或已打回</span>
        </div>
      </div>

      <YzSpinner :show="loading" :delay="SPIN_DELAY_MS">
        <div class="yz-table-panel">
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
                  class="yz-link yz-cell-main"
                  :to="`/projects/${row.project_id}`"
                  @click.stop
                >
                  {{ row.project_name }}
                </router-link>
              </template>
            </vxe-column>
            <vxe-column field="doc_version" title="对照的需求版本" width="110">
              <template #default="{ row }">
                <span class="yz-mono">{{ row.doc_version || '—' }}</span>
              </template>
            </vxe-column>
            <vxe-column field="submitted_at" title="提交时间" min-width="150">
              <template #default="{ row }">
                <span class="tabular-nums">{{ formatDateTime(row.submitted_at) }}</span>
              </template>
            </vxe-column>
            <vxe-column field="result" title="结论" width="140">
              <template #default="{ row }">
                <span class="yz-result-cell">
                  <span class="yz-pill" :class="`yz-pill--${row.result}`">
                    <i class="yz-dot" :class="`yz-dot--${row.result}`" aria-hidden="true" />
                    {{ row.result }}
                  </span>
                  <span
                    v-if="row.is_overdue"
                    class="yz-pill yz-pill--overdue"
                    title="待验收已超过约定时间"
                  >
                    已超时
                  </span>
                </span>
              </template>
            </vxe-column>
            <vxe-column title="操作" width="188" class-name="action-col">
              <template #default="{ row }">
                <div class="action-cell yz-action-cell">
                  <template v-if="row.result === '待验收' && canVerdict">
                    <YzButton
                      size="sm"
                      :disabled="busyId === row.id"
                      @click.stop="openReject(row)"
                    >
                      判打回
                    </YzButton>
                    <YzButton
                      variant="primary"
                      :loading="busyId === row.id"
                      :disabled="busyId === row.id"
                      @click.stop="onPass(row)"
                    >
                      判通过
                    </YzButton>
                  </template>
                  <span v-else class="yz-note yz-note--inline">{{ row.result === '待验收' ? '等验收人判' : '已出结论' }}</span>
                </div>
              </template>
            </vxe-column>
          </vxe-table>
        </div>
      </YzSpinner>

      <RejectRoundModal
        v-model:show="rejectModal"
        :round="currentRound"
        :assignee-options="assigneeOptions"
        @submitted="reload"
      />

      <!-- 待复验工单区块：数据与加载都收在子组件里，页面只接「要复验哪一条」 -->
      <PendingVerifySection
        ref="verifySection"
        :busy-id="busyId"
        @verify="openVerify"
      />

      <VerifyFollowUpModal
        v-model:show="verifyModal"
        :item="verifyTarget"
        :passed="verifyPassed"
        @done="onVerified"
      />
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useSpotlight } from '../composables/useSpotlight.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import { passConfirmText } from '../roundVerdict.js'
import RejectRoundModal from '../components/RejectRoundModal.vue'
import VerifyFollowUpModal from '../components/VerifyFollowUpModal.vue'
import EmptyState from '../components/EmptyState.vue'
import PendingVerifySection from './acceptance/PendingVerifySection.vue'
import YzButton from '../components/ui/YzButton.vue'
import YzSpinner from '../components/ui/YzSpinner.vue'
import { currentUser } from '../auth.js'

const { onPointerMove: onSpotlight } = useSpotlight()
const route = useRoute()
const router = useRouter()

// 研发判不了结论（后端也不会答应），菜单里不露、直接敲 URL 也只看到一段说明。
// 「能不能判结论」与「能不能看轮次」是两件事：qa / lead 能判；pm 能看但不能判。
//
// 管理员标记（users.is_admin）**不解锁**判结论：
// 后端 can_verdict 只看 role —— 标记给的是「管人、管空间、纠错」，
// 不是流程里的位置。前端多给这个按钮 = 点了必定 403。
const canVerdict = computed(() =>
  ['qa', 'product', 'admin'].includes(currentUser.value?.role)
)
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

// ---------------------------------------------------------------------------
// 待复验工单：列表在 PendingVerifySection 里，这里只管弹窗与「复验完刷新谁」
// ---------------------------------------------------------------------------
const verifySection = ref(null)
const verifyModal = ref(false)
const verifyTarget = ref(null)
const verifyPassed = ref(true)

function openVerify(row, passed) {
  verifyTarget.value = row
  verifyPassed.value = passed
  verifyModal.value = true
}

function onVerified() {
  verifySection.value?.reload()
  reload()
}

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
  // 待复验列表由 PendingVerifySection 自己挂载时拉（canReview 为 false 时整块不渲染）
})
</script>

<style scoped>
/* KPI 一行四张：窄屏两列，再窄一列 */
.yz-kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 1rem;
}
@media (max-width: 900px) {
  .yz-kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 480px) {
  .yz-kpi-strip {
    grid-template-columns: minmax(0, 1fr);
  }
}
/* 「待验收」是这个工作台的主数字，用强调色；「已超时」有值时给危险色 */
.yz-kpi__value--accent {
  color: var(--yz-accent);
}
.yz-kpi__value--danger {
  color: var(--yz-danger);
}

.yz-table-panel :deep(.vxe-body--row) {
  cursor: pointer;
}

/* 表格里的项目链接：默认墨色（数据行不该一片蓝），hover 才转强调色 */
.yz-link {
  color: var(--yz-ink);
  text-decoration: none;
}
.yz-link:hover {
  color: var(--yz-accent);
  text-decoration: underline;
}
.yz-link:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: 0.1875rem;
}
.yz-cell-main {
  font-weight: 500;
}
.yz-mono {
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.yz-note--inline {
  margin: 0;
}

.yz-result-cell {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
}
/* 结论药丸的三态：轮次只有「待验收 / 通过 / 打回」三种结论 */
.yz-pill--待验收 {
  color: var(--yz-pill-pending-fg);
  background: var(--yz-pill-pending-bg);
}
.yz-pill--通过 {
  color: var(--yz-pill-done-fg);
  background: var(--yz-pill-done-bg);
}
.yz-pill--打回 {
  color: var(--yz-pill-danger-fg);
  background: var(--yz-pill-danger-bg);
}
.yz-dot--待验收 {
  background: var(--yz-state-pending);
}
.yz-dot--通过 {
  background: var(--yz-state-done);
}
.yz-dot--打回 {
  background: var(--yz-state-danger);
}
.yz-pill--overdue {
  color: var(--yz-pill-pending-fg);
  background: var(--yz-pill-pending-bg);
}

</style>
