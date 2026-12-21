<template>
  <div class="fu-page">
    <header class="fu-head">
      <div class="fu-head-main">
        <h2 id="page-title">快速跟进工单</h2>
        <p class="fu-sub">
          <span>共 {{ rows.length }} 张工单</span>
          <span v-for="s in statusSummary" :key="s.key" class="fu-sub-item">
            <i class="pm-dot" :class="`pm-dot--${s.key}`" aria-hidden="true" />
            {{ s.title }} {{ s.count }}
          </span>
        </p>
        <!-- 「我的工作」：一行说清「我现在该干什么」。
             之前一进来只有「共 80 张工单」，用户得自己开「负责人」下拉找自己 ——
             80 张里找自己那几张，是这个页面最高频的动作，不该让用户自己做。
             按钮直接点，带的筛选条件写进 URL（刷新/分享/后退都还在）。 -->
        <div v-if="myWork" class="fu-mywork">
          <button
            type="button"
            class="fu-mywork-btn"
            :class="{ 'fu-mywork-btn--on': myScope === 'mine' }"
            :aria-pressed="myScope === 'mine'"
            @click="setMyScope(myScope === 'mine' ? '' : 'mine')"
          >
            <span class="fu-mywork-label">{{ myWork.label }}</span>
            <span class="fu-mywork-count tabular-nums">{{ myWork.count }}</span>
          </button>
          <span class="fu-mywork-note">{{ myWork.note }}</span>
        </div>
      </div>
      <div class="fu-head-actions">
        <div class="segmented" role="group" aria-label="视图切换">
          <button
            type="button"
            class="seg-btn"
            :class="{ 'seg-btn--active': view === 'board' }"
            :aria-pressed="view === 'board'"
            @click="setView('board')"
          >
            <svg
              viewBox="0 0 16 16"
              width="14"
              height="14"
              fill="none"
              stroke="currentColor"
              stroke-width="1.4"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="2.5" y="3" width="3" height="10" rx="1" />
              <rect x="6.5" y="3" width="3" height="6.5" rx="1" />
              <rect x="10.5" y="3" width="3" height="8" rx="1" />
            </svg>
            看板视图
          </button>
          <button
            type="button"
            class="seg-btn"
            :class="{ 'seg-btn--active': view === 'table' }"
            :aria-pressed="view === 'table'"
            @click="setView('table')"
          >
            <svg
              viewBox="0 0 16 16"
              width="14"
              height="14"
              fill="none"
              stroke="currentColor"
              stroke-width="1.4"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="2.5" y="3" width="11" height="10" rx="1.6" />
              <path d="M2.5 6.5h11M6.2 6.5V13" />
            </svg>
            表格视图
          </button>
        </div>
        <button type="button" class="ghost-btn" :disabled="loading" @click="reload">
          <svg
            class="ghost-btn-icon"
            :class="{ 'is-spinning': loading }"
            viewBox="0 0 16 16"
            width="14"
            height="14"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M13 8a5 5 0 1 1-1.5-3.6" />
            <path d="M13 2.8v2.8h-2.8" />
          </svg>
          刷新
        </button>
        <n-button type="primary" @click="createOpen = true">新建工单</n-button>
      </div>
    </header>

    <div class="fu-toolbar filter-card pm-toolbar" role="search" aria-label="快速跟进筛选">
      <div class="fu-search">
        <span class="field-label">搜索</span>
        <n-input
          class="fu-f-search"
          v-model:value="searchDraft"
          :input-props="{ 'aria-label': '搜索工单' }"
          placeholder="编号 / 标题 / 项目 / 负责人"
          clearable
          @keydown.enter.prevent="commitSearch"
        />
      </div>
      <div>
        <span class="field-label">项目</span>
        <n-select
          class="fu-f-project"
          aria-label="按项目筛选"
          v-model:value="projectFilter"
          :options="projectOptions"
          clearable
          placeholder="全部"
        />
      </div>
      <div>
        <span class="field-label">状态</span>
        <n-select
          class="fu-f-status"
          aria-label="按状态筛选"
          v-model:value="statusFilter"
          :options="statusFilterOptions"
          clearable
          placeholder="全部"
        />
      </div>
      <div>
        <span class="field-label">负责人</span>
        <n-select
          class="fu-f-assignee"
          aria-label="按负责人筛选"
          v-model:value="assigneeFilter"
          :options="assigneeOptions"
          clearable
          placeholder="全部"
        />
      </div>
      <div>
        <span class="field-label">严重度</span>
        <n-select
          class="fu-f-severity"
          aria-label="按严重度筛选"
          v-model:value="severityFilter"
          :options="severityOptions"
          clearable
          placeholder="全部"
        />
      </div>
      <div>
        <span class="field-label">来源</span>
        <n-select
          class="fu-f-source"
          aria-label="按来源筛选"
          v-model:value="sourceFilter"
          :options="sourceOptions"
          clearable
          placeholder="全部"
        />
      </div>
      <div>
        <span class="field-label">排序</span>
        <n-select
          class="fu-f-sort"
          aria-label="排序方式"
          v-model:value="sortMode"
          :options="sortOptions"
        />
      </div>
      <div v-if="hasActiveFilters" class="fu-toolbar-end">
        <span class="note">筛选后 {{ rows.length }} / 共 {{ rawRows.length }} 张</span>
        <n-button v-if="rows.length" size="small" quaternary @click="clearFilters">
          清除筛选
        </n-button>
      </div>
    </div>

    <div v-if="error" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="note retry-note">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <div v-if="view === 'table'" class="table-panel">
      <vxe-table
        ref="followUpsTableView"
        class="fu-table"
        show-overflow="title"
        :data="rows"
        :height="tableHeight"
        @cell-click="onCellClick"
      >
        <template #empty>
          <EmptyState
            :title="emptyTitle"
            :description="emptyDesc"
            :action-label="hasActiveFilters ? '清除筛选' : '新建工单'"
            @action="onEmptyAction"
          />
        </template>
        <vxe-column field="title" title="标题" min-width="200">
          <template #default="{ row }">
            <span class="fu-title-cell">
              <span class="cell-code">{{ shortCode(row) }}</span>
              <span class="cell-title">{{ row.title }}</span>
            </span>
          </template>
        </vxe-column>
        <vxe-column field="project_name" title="项目" min-width="96">
          <template #default="{ row }">
            <span v-if="row.project_name" class="cell-project">{{ row.project_name }}</span>
            <span v-else class="note-cell">—</span>
          </template>
        </vxe-column>
        <vxe-column field="assignee_name" title="负责人" width="70">
          <template #default="{ row }">{{ row.assignee_name || '未指派' }}</template>
        </vxe-column>
        <vxe-column field="source" title="来源" width="70" />
        <vxe-column field="severity" title="严重度" width="68">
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
        <vxe-column field="status" title="状态" width="88">
          <template #default="{ row }">
            <span class="status-pill" :class="`pm-status-pill--${row.status}`">
              <i class="pm-dot" :class="`pm-dot--${row.status}`" aria-hidden="true" />
              {{ row.status }}
            </span>
          </template>
        </vxe-column>
        <vxe-column field="responsibility" title="该谁负责" width="88">
          <template #default="{ row }">{{ row.responsibility || '—' }}</template>
        </vxe-column>
        <vxe-column field="reopen_count" title="被退回过几次" width="116">
          <template #default="{ row }">
            <span class="tabular-nums">{{ row.reopen_count ?? 0 }}</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="176">
          <template #default="{ row }">
            <div class="action-cell">
              <!-- 动作集合与看板、弹窗共用 followUpState.js 的 actionsFor，
                   三处不能各写各的：同一个状态在这里能做的，在那里也要能做。 -->
              <n-button
                v-for="a in actionsFor(row).primary"
                :key="a.key"
                size="small"
                :type="a.tone === 'primary' ? 'primary' : 'default'"
                :loading="pendingIds.includes(row.id)"
                :disabled="pendingIds.includes(row.id)"
                @click="applyCommand(row.id, row.status, a.target)"
              >
                {{ a.label }}
              </n-button>
              <!-- 终态不显示死按钮：说一句事实（与看板、弹窗同一句文案）。
                   全部合法转移都已经直出为上方的按钮，不再保留重复的「改状态…」下拉。 -->
              <span v-if="!actionsFor(row).primary.length" class="action-terminal">
                {{ actionsFor(row).terminal }}
              </span>
              <UndoButton :item="row" :disabled="pendingIds.includes(row.id)" @undo="openUndo(row)" />
            </div>
          </template>
        </vxe-column>
      </vxe-table>
    </div>

    <template v-else>
      <!-- 分组：按负责人 / 严重度 / 来源把看板切成若干横排。
           分组只是「在一屏里分区看」，跨区不能拖 —— 跨区意味着改属性，
           而改属性没有对应的命令（状态机只认状态流转）。 -->
      <div class="board-toolbar">
        <div class="lane-control">
          <span class="lane-label">分组方式</span>
          <n-select
            class="lane-select"
            aria-label="看板分组方式"
            :value="laneField"
            :options="laneOptions"
            @update:value="(v) => (laneField = v)"
          />
        </div>
        <span v-if="laneField" class="board-hint">同一组内可以拖动改状态；跨组不能拖</span>
        <span v-else class="board-hint">拖动卡片改状态</span>
      </div>

      <div v-if="loading && !rows.length" class="empty-board">加载中…</div>
      <div v-else-if="!rows.length" class="empty-state-panel">
        <EmptyState
          :title="emptyTitle"
          :description="emptyDesc"
          :action-label="hasActiveFilters ? '清除筛选' : '新建工单'"
          @action="onEmptyAction"
        />
      </div>

      <template v-else>
        <section
          v-for="sec in sections"
          :key="sec.key || '__all__'"
          class="lane"
          :data-lane="sec.key || undefined"
        >
          <h3 v-if="sec.title" class="lane-title">
            {{ sec.title }}
            <span class="count">{{ sec.total }}</span>
          </h3>
          <div
            class="board"
            :class="{
              'board--grouped': !!laneField,
              'board--wide': wideBoard,
            }"
          >
            <div
              v-for="col in visibleColumns"
              :key="col.key"
              class="col"
              :class="{ 'col--empty': colIsEmpty(col.key) }"
              :data-col="col.key"
              :aria-label="sec.title ? `${sec.title} / ${col.key}列` : `${col.key}列`"
            >
              <h3>
                <span class="col-state" :class="`pm-state--${col.key}`" aria-hidden="true">
                  <i />
                </span>
                <span class="col-title">{{ col.title }}</span>
                <span class="count">{{ sec.boards[col.key].length }}</span>
              </h3>
              <VueDraggable
                :key="`drg-${boardEpoch}`"
                v-model="sec.boards[col.key]"
                class="list"
                :group="sec.group"
                :animation="sortableAnimation"
                :delay="180"
                :delay-on-touch-only="true"
                :touch-start-threshold="5"
                :fallback-tolerance="6"
                ghost-class="card-ghost"
                chosen-class="card-chosen"
                @start="onDragStart"
                @end="onDragEnd"
              >
                <WorkItemCard
                  v-for="item in sec.boards[col.key]"
                  :key="`${boardEpoch}:${item.id}`"
                  :item="item"
                  :pending="pendingIds.includes(item.id)"
                  :error="cardErrors[item.id]"
                  @open="onCardOpen"
                >
                  <!-- 键盘替代路径：拖拽不是唯一入口（WCAG 2.5.7） -->
                  <template #actions>
                    <!-- 看板是主视图：推进主操作直接摆在卡片上，不再折叠进「改状态…」。
                         终态不显示死按钮，改说事实（与表格、弹窗同一句文案）。 -->
                    <n-button
                      v-for="a in actionsFor(item).primary"
                      :key="a.key"
                      size="small"
                      :type="a.tone === 'primary' ? 'primary' : 'default'"
                      :loading="pendingIds.includes(item.id)"
                      :disabled="pendingIds.includes(item.id)"
                      @click="move(item, a.target)"
                    >
                      {{ a.label }}
                    </n-button>
                    <span v-if="!actionsFor(item).primary.length" class="note action-terminal">
                      {{ actionsFor(item).terminal }}
                    </span>
                    <UndoButton
                      :item="item"
                      quaternary
                      :disabled="pendingIds.includes(item.id)"
                      @undo="openUndo(item)"
                    />
                    <span v-if="pendingIds.includes(item.id)" class="note" style="margin: 0">
                      提交中…
                    </span>
                  </template>
                </WorkItemCard>
              </VueDraggable>
            </div>
          </div>
        </section>
      </template>
    </template>

    <!-- 工单详情弹窗：点表格行或看板卡片打开 -->
    <FollowUpModal
      v-model:show="detailModal"
      :item="currentItem"
      :project-name="currentItem?.project_name || ''"
      @changed="onModalChanged"
    />

    <CreateFollowUpModal v-model:show="createOpen" @created="onCreated" />
    <UndoFollowUpModal v-model:show="undoModal" :target="undoTarget" @undone="reload" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { VueDraggable } from 'vue-draggable-plus'
import api from '../api/index.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { useFlipMove } from '../composables/useFlipMove.js'
import { prefersReducedMotion } from '../composables/useReducedMotion.js'
import { errorText, notify } from '../feedback.js'
import FollowUpModal from '../components/FollowUpModal.vue'
import CreateFollowUpModal from '../components/CreateFollowUpModal.vue'
import UndoButton from '../components/UndoButton.vue'
import UndoFollowUpModal from '../components/UndoFollowUpModal.vue'
import WorkItemCard from '../components/WorkItemCard.vue'
import EmptyState from '../components/EmptyState.vue'
import { useUndoFollowUp } from '../composables/useUndoFollowUp.js'
import { actionsFor, nextTransitions, runTransition } from '../followUpState.js'
import { severityHint } from '../terms.js'
import { currentUser } from '../auth.js'

const route = useRoute()
const router = useRouter()

/**
 * 视图选择写 URL：刷新 / 后退保持同一个视图。
 * 默认是看板 —— 看板是这个页面的主视图（拖拽改状态是主要动作），
 * 表格是「看明细 / 对账」的辅助视图。
 * URL 上没带 view 参数时就是看板；带了 table 才是表格。
 */
const view = computed({
  get: () => (route.query.view === 'table' ? 'table' : 'board'),
  set: (v) => router.replace({ query: { ...route.query, view: v } }),
})

const columns = [
  { key: '待处理', title: '待处理' },
  { key: '处理中', title: '处理中' },
  { key: '待确认', title: '待确认' },
  { key: '已关闭', title: '已关闭' },
]

const SEV_ORDER = ['P0', 'P1', 'P2', 'P3']
const SRC_ORDER = ['验收打回', '日常', '线上', '客户']

const board = reactive({ 待处理: [], 处理中: [], 待确认: [], 已关闭: [] })
// 看板子树的重建代号：自增一次就强制 Vue 整块重建看板。
//
// 为什么需要：SortableJS 直接搬 DOM 节点，Vue 的 vdom 不知道。跨泳道拖拽
// 被拒时 SortableJS 已经把节点搬到别的泳道去了，我们把它摘掉，但 vdom 里
// 那张卡片的 key 还在 —— Vue 认为它没变，复用同一个（已经被摘掉的）元素，
// 结果卡片彻底消失（DOM 里查不到 data-fid）。
// 光 syncBoard() 改数据没用：key 相同就复用节点。
// 自增这个代号作 :key，整棵子树重建，节点归位交给 vdom。
const boardEpoch = ref(0)

/**
 * 卡片跨列移动的空间连续性（FLIP）。
 *
 * 落位与回滚都走它：先量旧位置，DOM 更新后再量新位置，
 * 中间补一段过渡。否则卡片是「瞬间跳」过去的 ——
 * 实测松手那一帧 x 从 366 跳到 532、y 从 190 跳到 356，没有过渡帧。
 */
const flip = useFlipMove({})

/**
 * SortableJS 的让位补间时长。
 *
 * 「减少动态效果」时置 0：SortableJS 的 animation 是它自己逐帧改 transform
 * 的 JS 补间，CSS 的 @media (prefers-reduced-motion: reduce) 压不住它
 * （那条只管 animation-duration / transition-duration）。
 * 置 0 之后拖拽时其它卡片直接让位，不做滑行。
 *
 * FLIP 自己那侧在 useFlipMove 里已经判了，这里补的是 SortableJS 这侧。
 */
const sortableAnimation = computed(() => (prefersReducedMotion() ? 0 : 150))

const { data, loading, error, stale, run } = useAsyncList((signal) =>
  api.followUps({}, { signal })
)

/** 服务端返回的全部工单（未筛选）。 */
const rawRows = computed(() => data.value || [])

/** 批量写 URL query；空值直接从 query 中移除，避免留下 `?project=`。 */
function setQuery(patch) {
  const query = { ...route.query, ...patch }
  for (const key of Object.keys(query)) {
    if (query[key] === undefined || query[key] === null || query[key] === '') {
      delete query[key]
    }
  }
  router.replace({ query })
}

// ---- 筛选与搜索：全部写进 URL，刷新 / 后退 / 分享都保持同一视图 ----
const searchDraft = ref(String(route.query.q || ''))
let searchTimer = null

const projectFilter = computed({
  get: () => route.query.project || null,
  set: (v) => setQuery({ project: v || undefined }),
})
const statusFilter = computed({
  get: () => route.query.status || null,
  set: (v) => setQuery({ status: v || undefined }),
})
const assigneeFilter = computed({
  get: () => route.query.assignee || null,
  set: (v) => setQuery({ assignee: v || undefined }),
})
const severityFilter = computed({
  get: () => route.query.severity || null,
  set: (v) => setQuery({ severity: v || undefined }),
})
const sourceFilter = computed({
  get: () => route.query.source || null,
  set: (v) => setQuery({ source: v || undefined }),
})
/** 排序：默认严重度优先（P0 最前、同级新单在前）；可切最新 / 最早。 */
const sortMode = computed({
  get: () => route.query.sort || 'severity',
  set: (v) => setQuery({ sort: !v || v === 'severity' ? undefined : v }),
})
const sortOptions = [
  { label: '严重度优先', value: 'severity' },
  { label: '最新创建', value: 'newest' },
  { label: '最早创建', value: 'oldest' },
]

const projectOptions = computed(() => {
  const map = new Map()
  for (const r of rawRows.value) {
    if (r.project_id && !map.has(r.project_id)) map.set(r.project_id, r.project_name || r.project_id)
  }
  return [...map].map(([value, label]) => ({ label, value }))
})
const assigneeOptions = computed(() => {
  const map = new Map()
  let hasUnassigned = false
  for (const r of rawRows.value) {
    if (r.assignee_id) {
      if (!map.has(r.assignee_id)) map.set(r.assignee_id, r.assignee_name || r.assignee_id)
    } else {
      hasUnassigned = true
    }
  }
  const out = [...map].map(([value, label]) => ({ label, value }))
  if (hasUnassigned) out.push({ label: '未指派', value: '__none__' })
  return out
})
const statusFilterOptions = columns.map((c) => ({ label: c.title, value: c.key }))
const severityOptions = SEV_ORDER.map((s) => ({ label: s, value: s }))
const sourceOptions = SRC_ORDER.map((s) => ({ label: s, value: s }))

const hasActiveFilters = computed(
  () =>
    Boolean(
      String(route.query.q || '').trim() ||
        projectFilter.value ||
        statusFilter.value ||
        assigneeFilter.value ||
        severityFilter.value ||
        sourceFilter.value ||
        myScope.value
    )
)

/**
 * 「我的工作」：每个人打开页面第一眼要看到的东西。
 *
 * 为什么不能只靠「负责人」筛选器：那是七个下拉里的一个，用户得先知道
 * 自己叫什么、再开下拉、再选自己。80 张工单里找自己那几张是这个页面
 * 最高频的动作，不该让用户自己做。
 *
 * 各角色看到什么不一样（角色不同，要做的事就不同）：
 *   - 研发：自己负责的、还没做完的（待处理 / 处理中）
 *   - 验收人：等着他们确认的（待确认）
 *   - PM / 管理员：没人认领的（没人做，得有人接）
 *
 * 状态用 URL 里的 ?mine=1 表达，不新增后端接口：筛选还是在前端做，
 * 刷新 / 分享 / 后退都还在。
 */
const myScope = computed({
  get: () => (route.query.mine === '1' ? 'mine' : ''),
  set: (v) => setQuery({ mine: v === 'mine' ? '1' : undefined }),
})

/** 当前用户在这个页面上的「我的工作」范围；没有范围时返回 null（不显示按钮）。 */
const myScopeSpec = computed(() => {
  const role = currentUser.value?.role
  // 接口给的是 user_id，不是 id（/api/auth/me 的形状）。
  const id = currentUser.value?.user_id || currentUser.value?.id
  if (!role || !id) return null
  if (role === 'dev') {
    return { label: '我负责的', status: ['待处理', '处理中'], assigneeId: id, note: '你负责、还没做完的' }
  }
  if (role === 'qa') {
    return { label: '等我确认', status: ['待确认'], assigneeId: null, note: '研发说改好了，等你确认的' }
  }
  return { label: '没人认领', status: ['待处理'], assigneeId: '__none__', note: '还没人接手的' }
})

/** 「我的工作」命中数：不受当前筛选影响（否则数字会随筛选跳，用户不信它）。 */
const myWork = computed(() => {
  const spec = myScopeSpec.value
  if (!spec) return null
  const hit = rawRows.value.filter((r) => {
    if (!spec.status.includes(r.status)) return false
    if (spec.assigneeId === '__none__') return !r.assignee_id
    if (spec.assigneeId) return r.assignee_id === spec.assigneeId
    return true
  })
  // 一个都没有就不显示这个入口：一张恒为 0 的卡是摆设，
  // 用户点了得到一个空列表，反而以为功能坏了。
  //
  // 但**已经打开**这个筛选时不隐藏：否则用户点进来看到空列表，
  // 想关掉却找不到那个按钮（它消失了），只能改地址栏。
  if (!hit.length && !myScope.value) return null
  return { count: hit.length, note: spec.note, label: spec.label }
})

function setMyScope(v) {
  myScope.value = v
}

/** 筛选 + 排序后的工单；看板与表格共用这一份。 */
const rows = computed(() => {
  const keyword = String(route.query.q || '').trim().toLowerCase()
  const filtered = rawRows.value.filter((r) => {
    if (projectFilter.value && r.project_id !== projectFilter.value) return false
    if (statusFilter.value && r.status !== statusFilter.value) return false
    if (assigneeFilter.value) {
      if (assigneeFilter.value === '__none__') {
        if (r.assignee_id) return false
      } else if (r.assignee_id !== assigneeFilter.value) {
        return false
      }
    }
    if (severityFilter.value && r.severity !== severityFilter.value) return false
    if (sourceFilter.value && r.source !== sourceFilter.value) return false
    // 「我的工作」：按角色给的范围筛（见 myScopeSpec 的说明）。
    // 与其他筛选是「且」的关系：叠加在已有条件上，不悄悄清掉用户的其它选择。
    const spec = myScopeSpec.value
    if (myScope.value && spec) {
      if (!spec.status.includes(r.status)) return false
      if (spec.assigneeId === '__none__') {
        if (r.assignee_id) return false
      } else if (spec.assigneeId && r.assignee_id !== spec.assigneeId) {
        return false
      }
    }
    if (keyword) {
      const hay = [r.code, r.title, r.project_name, r.assignee_name, r.detail]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      if (!hay.includes(keyword)) return false
    }
    return true
  })
  const sorted = filtered.slice()
  if (sortMode.value === 'newest') {
    sorted.sort((a, b) => new Date(b.created_at || 0) - new Date(a.created_at || 0))
  } else if (sortMode.value === 'oldest') {
    sorted.sort((a, b) => new Date(a.created_at || 0) - new Date(b.created_at || 0))
  } else {
    sorted.sort((a, b) => {
      const ia = SEV_ORDER.indexOf(a.severity)
      const ib = SEV_ORDER.indexOf(b.severity)
      const sa = ia === -1 ? 99 : ia
      const sb = ib === -1 ? 99 : ib
      if (sa !== sb) return sa - sb
      return new Date(b.created_at || 0) - new Date(a.created_at || 0)
    })
  }
  return sorted
})

/**
 * 看板显示哪几列。
 *
 * 之前只在「状态筛选」生效时隐藏其它列；其余筛选（如「我负责的」）生效时，
 * 四个状态列照旧全排开 —— 筛选后三个列都是空的，一屏就被空列吃掉一半，
 * 用户得自己数哪一列有东西。
 *
 * 为什么不直接隐藏空列（那更干脆）：**隐藏 = 拖不动了**。
 * 看板的主要交互是「把卡拖到下一个状态」，目标列没了就没有落点，
 * 用户只能改用卡上的按钮 —— 那是降级，不是优化。
 *
 * 所以空列**压窄**而不是移除：留一条能看见、能落进去的窄条，
 * 拖过去之后那一列就有卡了，会自动恢复正常宽度。
 *
 * 全局：没有任何筛选时，四列全显示（空的列本身也是信息：
 * 「现在没有待验收的」）。
 */
const visibleColumns = computed(() => {
  if (statusFilter.value) return columns.filter((c) => c.key === statusFilter.value)
  if (!hasActiveFilters.value) return columns
  const nonEmpty = new Set(rows.value.map((r) => r.status))
  return columns
})

/** 这一列在当前筛选下有没有卡；没有的列压窄（但保留，当拖拽落点）。 */
function colIsEmpty(colKey) {
  return !rows.value.some((r) => r.status === colKey)
}

/** 有没有空列；有的话空列压窄（但保留，当拖拽落点）。 */
const hasEmptyColumn = computed(() =>
  hasActiveFilters.value && columns.some((c) => colIsEmpty(c.key))
)

/**
 * 看板是否需要「列里的卡片排成网格」。
 *
 * 只有一列有卡时（筛选后），那一列会拿到几乎整个宽度；
 * 卡片保持单列排布的话，一屏只看得到 4 张 —— 宽度浪费了。
 * 这时把列里的卡片排成网格，一屏能看 12 张。
 */
const wideBoard = computed(() => {
  const nonEmpty = columns.filter((c) => !colIsEmpty(c.key))
  // 非空列 ≤ 1 且总列数 ≥ 2 时才算「宽」
  return nonEmpty.length === 1 && columns.length > 1
})

/** 标题下的概览：只列出有工单的状态（空状态不占位） */
const statusSummary = computed(() =>
  columns
    .map((c) => ({
      key: c.key,
      title: c.title,
      count: rows.value.filter((r) => r.status === c.key).length,
    }))
    .filter((s) => s.count > 0)
)
// 表格高度：按真实表头/行高（40px）计算，行少不留底部空白，行多封顶 560 内滚
const tableHeight = computed(() => {
  const n = rows.value.length
  if (!n) return 220
  return Math.min(560, Math.max(80, 40 + n * 40))
})

const emptyTitle = computed(() => {
  if (loading.value) return '正在加载工单…'
  if (error.value) return '加载失败'
  if (rawRows.value.length) return '当前筛选下没有工单'
  return '还没有工单'
})
const emptyDesc = computed(() => {
  if (loading.value) return ''
  if (error.value) return '请点上方「重试」重新加载。'
  if (rawRows.value.length) return '调整或清除筛选条件，查看全部工单。'
  return '点右上角「新建工单」登记日常 / 线上 / 客户问题；验收判打回时会自动生成工单。'
})

function commitSearch() {
  if (searchTimer) clearTimeout(searchTimer)
  const next = String(searchDraft.value || '').trim()
  if (next !== String(route.query.q || '')) setQuery({ q: next || undefined })
}

function clearFilters() {
  if (searchTimer) clearTimeout(searchTimer)
  searchDraft.value = ''
  setQuery({
    q: undefined,
    project: undefined,
    status: undefined,
    assignee: undefined,
    severity: undefined,
    source: undefined,
    // 「我的工作」也是筛选：清不干净的话，用户点了「清除筛选」列表还是空的，
    // 会以为这个按钮坏了。
    mine: undefined,
  })
}

watch(
  () => route.query.q,
  (v) => {
    const next = String(v || '')
    if (next !== searchDraft.value) searchDraft.value = next
  }
)
watch(searchDraft, (v) => {
  if (searchTimer) clearTimeout(searchTimer)
  const next = String(v || '').trim()
  if (next === String(route.query.q || '')) return
  searchTimer = setTimeout(() => setQuery({ q: next || undefined }), 250)
})
/** 表格编号列：业务短码优先，缺失时退回 id 片段 */
function shortCode(row) {
  const code = String(row?.code || '').trim()
  if (code) return code
  return String(row?.id || '').replace(/-/g, '').slice(0, 8)
}
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: followUpsTableView } = useTableScroll(rows, 'follow-ups-table')

/**
 * 泳道（自定义分组）：看板按指定维度切成若干横排。
 *
 * 列永远是状态（状态机不认别的列），泳道只是「在一屏里按某维度分区看」。
 * 写进 URL（?lane=assignee|severity|source）—— 刷新/后退保持同一视图。
 * 跨泳道不能拖：跨泳道等于改属性，而改属性没有对应命令。
 *
 * 为什么没有「按优先级」：priority 是 severity 的副本（新建工单、验收打回
 * 都写同一个值），再加一个维度只会给用户一个「换个名字的按严重度」。
 */
const LANE_FIELDS = [
  { key: '', label: '不分组' },
  { key: 'assignee', label: '按负责人' },
  { key: 'severity', label: '按严重度' },
  { key: 'source', label: '按来源' },
]
const laneOptions = LANE_FIELDS.map((f) => ({ label: f.label, value: f.key }))
const laneField = computed({
  get: () => {
    const v = route.query.lane
    return LANE_FIELDS.some((f) => f.key === v) ? v : ''
  },
  set: (v) => router.replace({ query: { ...route.query, lane: v || undefined } }),
})

/** 一个工单在某泳道维度下的分组键（空值归到 __none__） */
function laneKeyOf(item, field) {
  if (!item) return '__none__'
  if (field === 'assignee') return item.assignee_id || '__none__'
  return item[field] || '__none__'
}
function laneTitleOf(key, field, sample) {
  if (key === '__none__') return field === 'assignee' ? '未指派' : '未填'
  if (field === 'assignee') return sample?.assignee_name || key
  return key
}

/** 当前泳道维度下有哪些泳道（按固定顺序排） */
const lanes = computed(() => {
  const field = laneField.value
  if (!field) return []
  const seen = new Map()
  for (const r of rows.value) {
    const k = laneKeyOf(r, field)
    if (!seen.has(k)) seen.set(k, laneTitleOf(k, field, r))
  }
  const entries = [...seen.entries()]
  const orderOf = (k) => {
    if (field === 'severity') {
      const i = SEV_ORDER.indexOf(k)
      return i === -1 ? 100 : i
    }
    if (field === 'source') {
      const i = SRC_ORDER.indexOf(k)
      return i === -1 ? 100 : i
    }
    return 0
  }
  entries.sort((a, b) => {
    if (a[0] === '__none__' && b[0] !== '__none__') return 1
    if (b[0] === '__none__' && a[0] !== '__none__') return -1
    if (field === 'assignee') return a[1].localeCompare(b[1], 'zh')
    return orderOf(a[0]) - orderOf(b[0])
  })
  return entries.map(([key, title]) => ({ key, title }))
})

/** 泳道模式下的看板：泳道 key → { 状态: 卡片[] }（v-model 要写回数组） */
const laneBoards = reactive({})

function rebuildLaneBoards() {
  const field = laneField.value
  for (const k of Object.keys(laneBoards)) delete laneBoards[k]
  if (!field) return
  const empty = () => ({ 待处理: [], 处理中: [], 待确认: [], 已关闭: [] })
  for (const l of lanes.value) laneBoards[l.key] = empty()
  for (const col of columns) {
    for (const item of board[col.key]) {
      const k = laneKeyOf(item, field)
      if (!laneBoards[k]) laneBoards[k] = empty()
      laneBoards[k][col.key].push(item)
    }
  }
}

/** 渲染用：无泳道时就是一个整体 section（boards = board），有泳道时每条泳道一个 section */
const sections = computed(() => {
  if (!laneField.value) {
    return [{ key: '', title: '', boards: board, total: rows.value.length, group: 'followup' }]
  }
  return lanes.value.map((l) => {
    const b = laneBoards[l.key] || { 待处理: [], 处理中: [], 待确认: [], 已关闭: [] }
    const total = columns.reduce((n, c) => n + (b[c.key]?.length || 0), 0)
    return {
      key: l.key,
      title: l.title,
      boards: b,
      total,
      // 泳道内共用一组名，跨泳道不同组 → SortableJS 不允许跨泳道落卡。
      //
      // put 用**函数形式**：SortableJS 在把卡片放进目标列之前问它
      // 「放不放得下」，返回 false 就当场拒绝，节点根本不会被搬走 ——
      // 这是唯一不留残局的时机。
      //
      // 为什么不用 onMove：vue-draggable-plus 0.6.1 会把所有 onXxx 选项
      // 包一层再传给 SortableJS，而那层包装**丢掉了返回值**，
      // onMove 里 return false 到不了 SortableJS（实测：卡片照样被搬走）。
      //
      // put 的参数是**两个 Sortable 实例**（不是 DOM 元素），
      // 泳道要从实例的 .el 上找。
      group: {
        name: `followup-${l.key}`,
        put: (to, from) => canDropInto(to?.el, from?.el),
      },
    }
  })
})

/**
 * 能不能把卡片放进目标列。
 * 跨泳道不行（状态机也管不了跨分组）；同泳道内可以。
 */
function canDropInto(toEl, fromEl) {
  const toLane = toEl?.closest?.('[data-lane]')?.dataset?.lane
  const fromLane = fromEl?.closest?.('[data-lane]')?.dataset?.lane
  if (!toLane || !fromLane || toLane === fromLane) return true
  // 拒绝时要说清楚为什么：否则卡片「弹回去」，用户只当是系统抽风。
  if (!crossLaneNotified.value) {
    crossLaneNotified.value = true
    notify.warning('不能在分组之间拖动。想换状态，用卡片上的「改状态」')
  }
  return false
}

/** 拖拽卡片所属的泳道（无泳道模式返回 null） */
function laneOfId(id) {
  if (!laneField.value) return null
  const item = rawRows.value.find((r) => r.id === id)
  return item ? laneKeyOf(item, laneField.value) : null
}

/**
 * 正在提交的工单 id 集合（卡片上加 pending 态，按钮禁用）。
 *
 * 原来这里是两个状态：busyId（单值，给按钮 loading/disabled）
 * 与 pendingIds（数组，给卡片 pending 态）。双轨会出事：
 * 并发提交两张卡时，B 的 finally 把 busyId 清空，A 的按钮就提前解禁了，
 * 用户能在 A 还没落库时再点一次。
 * 现在只有一个集合，两个用途都从它取。
 */
const pendingIds = ref([])
/**
 * 命令失败时，错误落在**哪张卡**上：id -> 错误文案。
 *
 * 为什么要就地提示：naive-ui 的 message 挂在屏幕顶部居中，
 * 实测离出错的卡片 356px —— 卡片在看板第四列而用户在看第一列时，
 * 提示完全在视野外，用户只看到卡片跳回去却不知道为什么。
 * 就地提示让「哪张卡出错了、为什么」和卡在一起。
 *
 * toast 仍然留着：屏幕顶部那条是全局信号，屏幕滚动后仍可见。
 */
const cardErrors = ref({})
/** 工单详情弹窗 */
const detailModal = ref(false)
const currentItem = ref(null)
/** 新建工单弹窗 */
const createOpen = ref(false)
/** 撤销弹窗（看板移动要可逆） */
const { undoModal, undoTarget, openUndo } = useUndoFollowUp(() => run())
/** 拖拽中标记：Esc 取消时置 dragCancelled，松手时据此回滚 */
const dragging = ref(false)
// 拖起时记下卡片的 id：dragend 时 dataTransfer 可能已被清空，
// 跨泳道兜底要靠它找出「那张被搬走的卡」。
let draggingFid = null
let dragCancelled = false
// 跨泳道拒绝提示只弹一次：onMove 在拖动过程中会反复触发。
const crossLaneNotified = ref(false)

/**
 * Esc 取消：靠 dragend 的 dropEffect 判定，不是靠 keydown。
 *
 * 为什么不用 keydown：原生 HTML5 拖拽进行时，浏览器**不派发 keydown** ——
 * 实测拖拽中按 Esc，window/document 上的 keydown 监听器一个都不触发，
 * 所以原来那个 onKeydown 永远等不到「已取消」，拖拽照常落库。
 *
 * 浏览器自己的取消信号在 dragend 上：按 Esc 取消时 dragend 立刻触发，
 * 且 dataTransfer.dropEffect === 'none'；正常拖拽松手是 'move'。
 * 两者都实测过，可以区分开。
 */
function onDragEndNative(e) {
  const dropEffect = e?.dataTransfer?.dropEffect
  if (dropEffect === 'none') {
    dragCancelled = true
    notify.info('已取消拖拽，松手后回滚')
    return
  }
  // 跨泳道拖拽：SortableJS 在 drop 阶段就按 group 名拒绝跨组落卡，
  // 但**节点已经被搬到另一条泳道的列里了**，而 @end 事件在跨组被拒时
  // 不触发 —— onDragEnd 里的清理逻辑没机会跑。结果那张卡从原泳道消失
  // （DOM 里查不到 data-fid，界面上就是「卡片不见了」）。
  //
  // 这里用原生 dragend 兜底：它是捕获阶段的，SortableJS 搬完节点后
  // 一定会冒泡上来。从 dataTransfer 里拿到被拖的 fid，判定它现在落在
  // 哪条泳道；跨了就把它摘掉并让 Vue 重建看板。
  if (!laneField.value) return
  // dragend 时 dataTransfer 可能已被清空，用拖起时记下的 fid 更可靠。
  const fid = draggingFid
  if (!fid) return
  const el = document.querySelector(`.card[data-fid="${fid}"]`)
  if (!el) return
  const fromLane = laneOfId(fid)
  const toLane = el.closest('[data-lane]')?.dataset?.lane
  if (!fromLane || !toLane || fromLane === toLane) return
  dropStaleNodes(fid)
  syncBoard()
  boardEpoch.value += 1
}

/**
 * 状态机：现在只有一份，在 src/followUpState.js（看板、弹窗、项目详情页共用）。
 * 这里曾单独写了一份，而且把「处理中」一律映射到 verify(passed=false)，
 * 服务端只接受「待确认」来源，于是状态机第一步在界面上永远 409。
 */

function setView(v) {
  view.value = v
}

function reload() {
  run()
}

function onEmptyAction() {
  if (hasActiveFilters.value) clearFilters()
  else createOpen.value = true
}

/** 新建成功后刷新列表；当前筛选下能看到就顺手打开详情 */
async function onCreated(res) {
  await run()
  const created = (data.value || []).find((r) => r.id === res?.follow_up_id)
  if (created) openDetail(created)
}

/**
 * 弹窗里执行状态流转成功后：
 * 1) 先乐观更新 currentItem.status，让弹窗里的状态药丸与动作按钮立刻翻到新状态；
 * 2) 重新拉列表，按 id 用服务端最新行替换 currentItem；
 * 3) 若工单已不在当前筛选结果里，关闭弹窗。
 */
async function onModalChanged(target) {
  const current = currentItem.value
  if (current && target) {
    currentItem.value = { ...current, status: target }
  }
  await run()
  if (!currentItem.value) {
    detailModal.value = false
    return
  }
  const updated = (data.value || []).find((r) => r.id === currentItem.value.id)
  if (updated) {
    currentItem.value = updated
  } else {
    detailModal.value = false
    currentItem.value = null
  }
}

/** 打开工单详情弹窗 */
function openDetail(item) {
  if (!item) return
  currentItem.value = item
  detailModal.value = true
}

/**
 * 点卡片打开详情。
 * 两种情况不打开：刚拖完（拖拽自带 click）、正在提交。
 * 「点在操作按钮上」由卡片组件自己挡（它把动作区排除在点击之外）。
 */
function onCardOpen(item) {
  if (dragging.value) return
  if (pendingIds.value.includes(item.id)) return
  openDetail(item)
}

/** 表格行点击（操作列除外） */
function onCellClick({ row, column }) {
  if (column?.title === '操作') return
  openDetail(row)
}

function syncBoard() {
  const list = rows.value
  for (const c of columns) {
    board[c.key] = list.filter((r) => r.status === c.key).map((r) => ({ ...r }))
  }
  rebuildLaneBoards()
}

async function applyCommand(id, from, to) {
  if (pendingIds.value.includes(id)) return
  pendingIds.value = [...pendingIds.value, id]
  // 乐观：先在本地挪卡片（空间连续性，卡片立刻在新列，不用等网络）
  //
  // 为什么不能按列反查：vue-draggable-plus 在 @end 之前就先发了
  // update:modelValue —— 它把 DOM 顺序写回数组，源列里已经没有这张卡了。
  // 实测 @end 时 board['待处理'] 只剩 14 条，find() 返回 undefined，
  // 整个乐观块被跳过：卡片同时留在两列，列计数也错（15/16 而不是 14/15）。
  //
  // 改成按 id 在所有列里找：不管它此刻在哪列，都能把它摘出来。
  //
  // 挪之前量一次位置（FLIP 的 First）。
  // 拖拽路径已经在 onDragStart 量过了（那时节点还在原列）；
  // 按钮/下拉路径是在这里才发生移动，所以在这里量。
  if (!flip.hasCaptured()) flip.capture()
  const srcCol = columns.find((c) => board[c.key].some((r) => r.id === id))
  const item = srcCol ? board[srcCol.key].find((r) => r.id === id) : null
  if (item) {
    board[srcCol.key] = board[srcCol.key].filter((r) => r.id !== id)
    board[to] = [...board[to], { ...item, status: to }]
    rebuildLaneBoards()
  }
  await nextTick()
  flip.play()
  try {
    // 走共享状态机（与表格、项目详情页、弹窗同一份转移表）
    await runTransition(from, to, api, id)
    // 这次成功了，卡上之前挂的错误就过时了，清掉
    if (cardErrors.value[id]) {
      const next = { ...cardErrors.value }
      delete next[id]
      cardErrors.value = next
    }
    await run()
  } catch (e) {
    // 回滚：服务端拒绝（非法转移 / 越权）时以服务端数据为准重排卡片
    //
    // 回滚也走一遍 FLIP：卡片从「乐观放的位置」滑回「服务端说的位置」，
    // 用户能看到它「被退回」，而不是凭空跳回去。
    flip.capture()
    syncBoard()
    await nextTick()
    flip.play()
    // 错误提示落在出错的那张卡上（就地），不只是屏幕顶上的 toast
    cardErrors.value = { ...cardErrors.value, [id]: errorText(e) }
    notify.error(e)
  } finally {
    pendingIds.value = pendingIds.value.filter((x) => x !== id)
  }
}

function move(item, target) {
  if (!item) return
  const from = item.status
  if (from === target) return
  // 非法转移不发给服务端：直接提示并按服务端数据重排
  if (!nextTransitions(from).some((t) => t.target === target)) {
    notify.warning(`状态机不支持把「${from}」改成「${target}」`)
    reload()
    return
  }
  applyCommand(item.id, from, target)
}

/**
 * 拖拽落点按「指针在哪一列」判定，不看 SortableJS 的 e.to。
 * 原因（详见 docs/13 §4.8）：列表元素只有卡片高，视觉上是整列；
 * 指针坐标的命中区与用户看到的一致，空列也能落。
 */
function columnAtPoint(x, y, lane) {
  const cols = document.querySelectorAll('[data-col]')
  for (const el of cols) {
    if (lane) {
      // 泳道模式：只看同一条泳道里的列（跨泳道不可拖）。
      const holder = el.closest('[data-lane]')
      if (!holder || holder.dataset.lane !== lane) continue
    }
    const r = el.getBoundingClientRect()
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) {
      return el.dataset.col
    }
  }
  return null
}

/**
 * 跨泳道拖拽：SortableJS 的 group 名按泳道分开，本来就禁止跨组落卡。
 * 但「禁止」发生在 drop 阶段 —— 那时 SortableJS 已经把节点搬到另一条泳道
 * 的列里了，而 @end 事件在跨组被拒时**不触发**，我们的清理逻辑没机会跑：
 * 结果卡片从原泳道消失（DOM 里查不到 data-fid）。
 *
 * 拦截放在 group.put（函数形式）里 —— SortableJS 在**把节点搬走之前**
 * 问它「放不放得下」，返回 false 就当场拒绝，节点没动过，不需要任何清理。
 */
function onDragStart(e) {
  dragging.value = true
  dragCancelled = false
  crossLaneNotified.value = false
  draggingFid = e.item?.dataset?.fid || null
  // FLIP 的 First 必须在**拖起时**量：松手后 SortableJS 已经把节点
  // 搬到目标列了，那时再量量到的已经是新位置，没有「旧位置」可补间。
  flip.capture()
}

async function onDragEnd(e) {
  dragging.value = false
  const fid = e.item?.dataset?.fid
  const from = e.item?.dataset?.status
  if (dragCancelled) {
    // Esc 取消：把 SortableJS 搬动过的节点清掉，再按服务端数据重排。
    //
    // 为什么必须清：SortableJS 直接搬 DOM 节点，Vue 的 vdom 并不知道 ——
    // 它仍以为那张卡在原列。取消后 SortableJS 把节点放回原列末尾，
    // Vue 随后按新数据重渲染又画了一份，于是同一张卡在原列出现两份
    // （实测 DOM 里同一 fid 两个节点）。
    //
    // 做法：把该 fid 的所有节点从 DOM 摘掉，Vue 的 vdom 里也就只剩下
    // 「这个位置该有一张卡」；run() 重新取数后 Vue 会重建它们，
    // 节点归位交给 vdom，不再手工 appendChild（手工搬会跟 vdom 打架）。
    if (fid) {
      dropStaleNodes(fid)
      syncBoard()
      // 强制重建：只删节点 + 改数据不够 —— vdom 里那张卡的 key 没变，
      // Vue 会复用那个已经被摘掉的元素，结果卡片彻底不见了。
      boardEpoch.value += 1
      await nextTick()
    }
    dragCancelled = false
    await run()
    return
  }
  if (!fid) {
    await run()
    return
  }
  const ev = e.originalEvent
  const lane = laneOfId(fid)
  const byPointer =
    ev && typeof ev.clientX === 'number'
      ? columnAtPoint(ev.clientX, ev.clientY, lane)
      : null
  // 泳道模式不允许走 e.to 兜底：它可能是另一条泳道的列（跨泳道不可拖）
  const to = byPointer || (lane ? null : e.to?.closest?.('[data-col]')?.dataset?.col)
  // 同列内排序 / 松手仍在原列：不动库，只刷视图（列表顺序以服务端排序为准）
  if (!to || to === from) {
    // 跨泳道落点被拒时，SortableJS 已经把节点搬到**另一条泳道**的列里了。
    // 不清掉它，Vue 会在原列再画一张 → 同一张卡在两条泳道各出现一份
    // （实测跨泳道拖拽后，DOM 里卡片的 closest('[data-lane]') 指向错误的泳道）。
    // Esc 取消路径已经这么做了；跨泳道拒绝这条路径原来漏了。
    //
    // 光 dropStaleNodes 还不够：board 数组没变，Vue 的 vdom 认为卡片还在原位，
    // 不会重画 —— 必须 syncBoard() 让它按数据重新排一次。
    if (fid && lane && to !== from) {
      dropStaleNodes(fid)
      syncBoard()
      // 强制重建看板子树：光删节点 + 改数据不够，vdom 会复用那个已被摘掉的
      // 元素，卡片就彻底不见了。自增 boardEpoch 让 Vue 整块重挂。
      boardEpoch.value += 1
      await nextTick()
    }
    await run()
    return
  }
  // 非法转移不发给服务端：提示并按服务端数据重排
  if (!nextTransitions(from).some((t) => t.target === to)) {
    notify.warning(`状态机不支持把「${from}」拖到「${to}」，已回滚`)
    await run()
    return
  }
  // 搬成功了也要清 SortableJS 搬过去的那个旧节点。
  //
  // SortableJS 直接搬 DOM 节点，Vue 的 vdom 不知道它被搬了。
  // 乐观更新把 board 里那张卡挪到新列后，Vue 会在新列画一张新的，
  // 而 SortableJS 搬过去的旧节点还留在原列 —— 同一张卡出现两份，
  // 列计数也多一个（实测 DOM 里 61 张卡，数据层是 60）。
  //
  // 清掉旧节点后，位置交给 Vue 的 vdom：它按 board 画，
  // 原列少一张（数据层已经是 14），新列多一张（16）。
  dropStaleNodes(fid)
  await applyCommand(fid, from, to)
}

/**
 * 把 SortableJS 搬动过的旧节点从 DOM 摘掉。
 *
 * SortableJS 直接搬 DOM 节点，Vue 的 vdom 并不知道这回事：
 * 它仍按 board 画卡片，于是被搬走的那张卡会留下一个「幽灵节点」，
 * 同一张卡在 DOM 里出现两次。
 *
 * 摘掉之后 Vue 按 board 重画，位置由数据说了算，不再有幽灵。
 * 只摘被搬的那张卡（按 fid 定位），别的卡不动。
 */
function dropStaleNodes(fid) {
  if (!fid) return
  document.querySelectorAll(`.card[data-fid="${fid}"]`).forEach((n) => n.remove())
}

/**
 * 挂 dragend 监听（捕获阶段）：SortableJS 自己也在 dragend 上处理 drop，
 * 捕获阶段先跑，能在它 apply 之前把「这次是取消」标记好。
 *
 * 用 capture 是必须的：dragend 冒泡时 SortableJS 已经处理完了，
 * 那时再标记就晚了。
 */
function onMountedDragend() {
  document.addEventListener('dragend', onDragEndNative, true)
}

watch(rows, syncBoard)
watch(laneField, rebuildLaneBoards)
watch(error, (e) => {
  if (e) notify.error(e)
})

onMounted(() => {
  run()
  onMountedDragend()
})
onUnmounted(() => {
  document.removeEventListener('dragend', onDragEndNative, true)
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<style scoped>
/* 快速跟进页：清晰的页头 + 分段视图切换 + 无灰井的看板列 + 白卡片。 */
.fu-page {
  max-width: 1440px;
}

/* 页头：与全局 .pm-page-head 同构（20px 标题 + 发丝线分隔，操作区在右） */
.fu-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--pm-gap-16);
  padding-bottom: var(--pm-gap-14);
  margin-bottom: var(--pm-gap-20);
  border-bottom: 1px solid var(--pm-line);
}
.fu-head-main {
  min-width: 0;
}
.fu-head h2 {
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
  letter-spacing: -0.02em;
}
.fu-sub {
  margin: var(--pm-gap-6) 0 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--pm-gap-4) var(--pm-gap-6);
  font-size: var(--pm-text-caption);
  line-height: 1.5;
  color: var(--pm-ink-ghost);
}
.fu-sub-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 7px;
  border: 1px solid var(--pm-line);
  border-radius: 999px;
  background: var(--pm-ground);
  color: var(--pm-ink-soft);
}
/* 「我的工作」：一个按钮 + 一句解释。
   做成可点的按钮而不是文字，是因为它是一个真开关（点了就只看待做的，
   再点取消）；做成按钮也能让用户一眼看出「这里能筛」，
   而不像一句说明文字那样容易被当成装饰跳过去。
   选中态用墨色实底 + 反白字，与项目页 KPI 卡的选中态同一套语言。 */
.fu-mywork {
  margin-top: var(--pm-gap-10);
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
  flex-wrap: wrap;
}
.fu-mywork-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-8);
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--pm-line-strong);
  border-radius: var(--pm-radius);
  background: var(--pm-ground);
  color: var(--pm-ink);
  font-family: inherit;
  font-size: var(--pm-text-caption);
  font-weight: 500;
  cursor: pointer;
  transition: background var(--pm-dur) var(--pm-ease),
    border-color var(--pm-dur) var(--pm-ease);
}
.fu-mywork-btn:hover {
  background: var(--pm-layer);
  border-color: var(--pm-ink-ghost);
}
.fu-mywork-btn:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.fu-mywork-btn--on {
  background: var(--pm-ink);
  border-color: var(--pm-ink);
  color: var(--pm-ground);
}
.fu-mywork-btn--on:hover {
  background: var(--pm-ink);
  border-color: var(--pm-ink);
}
.fu-mywork-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--pm-layer);
  color: var(--pm-ink-soft);
  font-size: var(--pm-text-micro);
  font-weight: 600;
}
.fu-mywork-btn--on .fu-mywork-count {
  /* 激活态是反色：按钮底转深，字转浅。用 token 表达，
     不要写 rgba(255,255,255,.22) 这种硬编码 —— 半透明白在不同底色上
     深浅不一，而且全仓「.vue 无硬编码色值」的检查会拦下来。 */
  background: var(--pm-ink);
  color: var(--pm-ground);
}
.fu-mywork-note {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.fu-head-actions {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
  flex-shrink: 0;
}

/* 搜索 / 筛选 / 排序工具条：与项目列表共用 .filter-card.pm-toolbar 的扁平工具条形态 */
.fu-toolbar {
  margin-bottom: var(--pm-gap-16);
}
.fu-f-search { width: 150px; }
.fu-f-project { width: 120px; }
.fu-f-status { width: 96px; }
.fu-f-assignee { width: 104px; }
.fu-f-severity { width: 84px; }
.fu-f-source { width: 96px; }
.fu-f-sort { width: 136px; }
.fu-toolbar-end {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.fu-toolbar-end .note {
  margin: 0;
}
.empty-state-panel {
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  box-shadow: var(--pm-shadow-panel);
}

/* 分段控件：看板视图 / 表格视图（外高 28px，与全站控件同高） */
.segmented {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  padding: 1px;
  background: var(--pm-layer);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
}
.seg-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 24px;
  padding: 0 9px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  font: inherit;
  font-size: var(--pm-text-sm);
  font-weight: 500;
  line-height: 1;
  color: var(--pm-ink-faint);
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--pm-dur) var(--pm-ease),
    color var(--pm-dur) var(--pm-ease), box-shadow var(--pm-dur) var(--pm-ease);
}
.seg-btn:hover {
  color: var(--pm-ink);
}
.seg-btn--active {
  background: var(--pm-ground);
  color: var(--pm-ink);
  box-shadow: var(--pm-shadow-segment);
}
.seg-btn:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 1px;
}

/* 刷新按钮（28px 高，与 naive 按钮一致） */
.ghost-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  border: 1px solid var(--pm-line-strong);
  border-radius: var(--pm-radius);
  background: var(--pm-ground);
  font: inherit;
  font-size: var(--pm-text-sm);
  font-weight: 500;
  line-height: 1;
  color: var(--pm-ink-soft);
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--pm-dur) var(--pm-ease),
    border-color var(--pm-dur) var(--pm-ease), color var(--pm-dur) var(--pm-ease);
}
.ghost-btn:hover {
  background: var(--pm-surface);
  color: var(--pm-ink);
}
.ghost-btn:disabled {
  opacity: 0.6;
  cursor: default;
}
.ghost-btn:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.ghost-btn-icon {
  flex: none;
}
.ghost-btn-icon.is-spinning {
  animation: fu-spin 0.8s linear infinite;
}
@keyframes fu-spin {
  to {
    transform: rotate(360deg);
  }
}
.retry-note {
  margin: 0;
}

/* 表格视图：白色面板包住表格（贴边、圆角 10） */
.table-panel {
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  box-shadow: var(--pm-shadow-panel);
  overflow: hidden;
  padding: 0;
}
.table-panel :deep(.fu-table) {
  --vxe-ui-table-header-background-color: transparent;
}
.table-panel :deep(.fu-table .vxe-header--column) {
  background: transparent;
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
  font-weight: 500;
  letter-spacing: 0;
}
.table-panel :deep(.fu-table .vxe-body--row) {
  cursor: pointer;
}
.table-panel :deep(.fu-table .vxe-body--row:hover) {
  background: var(--pm-surface);
}
.table-panel :deep(.fu-table .action-cell) {
  gap: var(--pm-gap-4);
}
.fu-title-cell {
  display: inline-flex;
  align-items: baseline;
  gap: var(--pm-gap-6);
  min-width: 0;
  max-width: 100%;
}
.cell-code {
  flex: none;
  font-family: var(--pm-font-mono);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  letter-spacing: 0.01em;
}
.cell-title {
  min-width: 0;
  font-weight: 500;
  color: var(--pm-ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cell-project {
  font-weight: 450;
  color: var(--pm-ink-soft);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.note-cell {
  color: var(--pm-ink-ghost);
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
.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 22px;
  padding: 0 8px;
  border-radius: 999px;
  font-size: var(--pm-text-caption);
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

/* 看板工具条：泳道选择 + 提示 */
.board-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-16);
  padding: var(--pm-gap-8) var(--pm-gap-12);
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  box-shadow: var(--pm-shadow-panel);
  flex-wrap: wrap;
}
.lane-control {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.lane-label {
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-ghost);
}
.lane-select {
  width: 152px;
}
.board-hint {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.empty-board {
  padding: var(--pm-gap-32) 0;
  text-align: center;
  font-size: var(--pm-text-body);
  color: var(--pm-ink-ghost);
}

/* 看板：四列等宽，列本身不铺灰底（去掉大灰井），列头一条发丝线 */
.lane {
  margin-bottom: var(--pm-gap-16);
}
.lane-title {
  margin: 0 0 var(--pm-gap-8);
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  font-size: var(--pm-text-body);
  font-weight: 600;
  color: var(--pm-ink);
}
.lane-title .count {
  margin-left: 0;
}
.board {
  /* 用 flex 而不是 grid：grid 的所有列共享一套列宽定义，
     没法让「空列窄、有卡列宽」共存 —— 而这正是筛选后需要的。
     flex 下每个列自己定宽：空的 flex: 0 0 72px（拖拽落点），
     有卡的 flex: 1 1 0（平分剩下的）。 */
  display: flex;
  gap: var(--pm-gap-20);
  align-items: flex-start;
}
.col {
  /* 列本身是纵向 flex（列头 + 卡片列表） */
  display: flex;
  flex-direction: column;
  /* 有卡的列平分宽度；空列用 .col--empty 压窄 */
  flex: 1 1 0;
  min-width: 0;
}
/* 空列：窄条，但**不隐藏** —— 它是拖拽的落点。
   宽度留 96px：够放下「待处理」三个字横排（竖排折行很难看），
   也够把卡拖进去。 */
.col--empty {
  flex: 0 0 96px;
  max-width: 96px;
  min-height: 120px;
  opacity: 0.72;
}
.col--empty .col-title {
  font-size: var(--pm-text-micro);
  letter-spacing: -0.02em;
}
/* 空列里只留状态名（状态点与计数省掉：窄条塞不下，计数本来就是 0）。 */
.col--empty .col-state,
.col--empty .count {
  display: none;
}
.col--empty .list {
  min-height: 100px;
  /* 强制单列：下面 .board--wide 的多列规则按父级选，
     这里再钉一次，免得以后改选择器时漏回 260px 造成横向溢出
     （实测空列 scrollWidth 260 > clientWidth 96，整个看板多出 164px）。 */
  grid-template-columns: minmax(0, 1fr);
}
.col--empty .list:empty::before {
  content: '空';
  padding: 10px 4px;
  font-size: var(--pm-text-micro);
}
.col {
  min-height: calc(100vh - 300px);
  padding: 0;
  background: transparent;
}
.col h3 {
  margin: 0 0 var(--pm-gap-12);
  padding: 2px 2px 10px;
  border-bottom: 1px solid var(--pm-line);
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  font-size: var(--pm-text-body);
  font-weight: 600;
  line-height: 20px;
  color: var(--pm-ink);
}
/* 列头状态点：实心小圆点，颜色走 .pm-state--* token */
.col-state {
  width: 18px;
  height: 18px;
  display: grid;
  place-items: center;
  flex: none;
}
.col-state i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
  display: block;
}
.count {
  margin-left: auto;
  min-width: 22px;
  height: 20px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--pm-layer);
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
  font-weight: 600;
  line-height: 20px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
/* 列表撑满整列：可拖放面积 = 用户看到的那一列 */
.list {
  flex: 1;
  min-width: 0;
  min-height: 220px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--pm-gap-10);
  align-content: start;
  padding-bottom: 4px;
}

/* 列变宽时（比如筛选后只剩一列有卡），列里的卡片排成多列网格：
   否则一张宽列里卡片竖着排，一屏只能看 4 张；排成网格能看 12 张。
   minmax(260px, 1fr) 保证卡片不会窄到标题折行。

   只给**有卡的列**用：空列是 96px 窄条，里面的网格若也按 260px 排，
   内容宽度会超出窄条（实测 scrollWidth 260 > clientWidth 96），
   整个看板就多出 164px 横向溢出。 */
.board--wide .col:not(.col--empty) .list {
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
}
/* 空列给一句「暂无工单」，不做大框 */
.list:empty::before {
  content: '暂无工单';
  display: block;
  padding: 22px 12px;
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
  text-align: center;
}
/* 泳道模式：列高只够放下卡片与一个拖放区，让多条泳道能在首屏并列比较；
   空列不再逐条重复「暂无工单」（每条泳道 × 3 个空列会变成噪音）。 */
.board--grouped .col {
  min-height: 180px;
}
.board--grouped .list {
  min-height: 120px;
}
.board--grouped .list:empty::before {
  content: none;
}
/* vuedraggable 的拖拽幽灵态 */
.card-ghost {
  opacity: 0.45;
}

@media (max-width: 1080px) {
  /* 窄屏：列换行排（flex-wrap），每行两张。
     grid 时代这里写的是 grid-template-columns，board 改成 flex 后它就不生效了。 */
  .board {
    flex-wrap: wrap;
  }
  .col {
    flex: 1 1 calc(50% - var(--pm-gap-10));
    min-height: 220px;
  }
  .col--empty {
    flex: 0 0 72px;
  }
  /* 只剩一列有卡时，让它**独占一行**。
     否则三个空窄条（72×3）+ 间隙会从一列里抢走 300px 宽，
     那一列只剩 434px —— 卡片按 minmax(260px) 排就只排得下一列，
     白白浪费了「多列网格」的意图。
     独占一行后列宽回到整行，卡片能排两到三列。 */
  .board--wide .col:not(.col--empty) {
    flex: 1 0 100%;
  }
}
@media (max-width: 640px) {
  .fu-head {
    flex-direction: column;
  }
  .fu-head-actions {
    width: 100%;
    justify-content: space-between;
    flex-wrap: wrap;
  }
  .board {
    grid-template-columns: minmax(0, 1fr);
  }
  .col {
    min-height: 140px;
  }
  .list {
    min-height: 120px;
  }
}
</style>
