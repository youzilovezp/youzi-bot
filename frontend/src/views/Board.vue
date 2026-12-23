<template>
  <!-- 看板工作台：一个看板范围 + 三个视图（概览 / 看板 / 表格）。
       视图读的是同一批工单；视图、筛选与范围都在 URL query 里（可分享、可后退）。
       （2026-12-24 用户按截图红框：第四页「统计」页签已移除；
       老链接 ?view=stats 不认，回落到默认的看板视图。）

       2026-12-24（用户要求）：顶部原来那个「全部项目」范围下拉、刷新按钮和面包屑
       都删了，范围改成筛选条上的【空间】【项目】【负责人】三类过滤，默认落在
       当前账号所属第一个空间的第一个项目。 -->
  <div class="bl-page">
    <header class="bl-head">
      <div class="bl-head-top">
        <h2 id="page-title" class="bl-title">看板</h2>
      </div>

      <div class="bl-tabs-row">
        <nav class="bl-tabs" role="tablist" aria-label="看板视图">
          <button
            v-for="(t, i) in TABS"
            :key="t.key"
            :id="`board-tab-${t.key}`"
            :ref="(el) => setTabRef(el, i)"
            type="button"
            role="tab"
            class="bl-tab"
            :class="{ 'bl-tab--active': view === t.key }"
            :aria-selected="view === t.key"
            :tabindex="view === t.key ? 0 : -1"
            @click="setView(t.key)"
            @keydown="onTabKeydown($event, i)"
          >
            {{ t.label }}
          </button>
        </nav>
      </div>

      <div class="bl-filters" role="search" aria-label="看板筛选">
        <button
          v-if="myWork && showWorkFilters"
          type="button"
          class="bl-tool-btn bl-mine"
          :class="{ 'bl-tool-btn--on': myScope === 'mine' }"
          :aria-pressed="myScope === 'mine'"
          :title="myWork.note"
          @click="toggleMine"
        >
          {{ myWork.label }}
          <span class="tabular-nums">{{ myWork.count }}</span>
        </button>
        <n-input
          v-if="showWorkFilters"
          v-model:value="filters.q"
          size="small"
          clearable
          class="bl-search"
          placeholder="搜索编号 / 标题"
          aria-label="搜索卡片"
        />
        <span class="bl-filter-label">空间</span>
        <n-select
          v-model:value="spaceValue"
          size="small"
          class="bl-filter"
          placeholder="选择空间"
          aria-label="按空间筛选"
          :options="spaceOptions"
          :disabled="!mySpaces.length"
        />
        <span class="bl-filter-label">项目</span>
        <n-select
          v-model:value="scopeId"
          size="small"
          class="bl-filter bl-filter--project"
          placeholder="选择项目"
          aria-label="按项目筛选"
          :options="projectOptions"
        />
        <span v-if="showWorkFilters" class="bl-filter-label">负责人</span>
        <n-select
          v-if="showWorkFilters"
          v-model:value="filters.assignee"
          size="small"
          clearable
          filterable
          class="bl-filter"
          placeholder="全部负责人"
          aria-label="按负责人筛选"
          :options="assigneeOptions"
        />
        <span v-if="showWorkFilters" class="bl-count" aria-live="polite">
          <template v-if="hasFilter">筛选后 {{ rows.length }} / 共 {{ rawRows.length }} 张</template>
          <template v-else>共 {{ rawRows.length }} 张</template>
        </span>
        <span v-if="requirementFilterLabel" class="bl-hint">按需求筛选：{{ requirementFilterLabel }}</span>
        <button v-if="hasFilter" type="button" class="bl-tool-btn bl-tool-btn--on" @click="clearFilters">
          清空筛选
        </button>
        <span class="bl-tools-spacer"></span>
        <n-button size="small" quaternary :loading="loading" @click="reload">刷新</n-button>
      </div>
    </header>

    <div class="bl-body" :class="{ 'bl-body--stale': loading && rows.length }" :aria-busy="loading ? 'true' : undefined">
      <div
        v-if="spacesReady && !spacesList.error.value && mySpaces.length === 0 && scopeId !== 'all'"
        class="bl-hint bl-scope-note"
      >
        尚未加入空间，当前显示全部项目。加入空间请联系管理员。
      </div>

      <!-- 当前空间下还没有项目：明确告诉用户这不是「卡片没了」，只是空间是空的 -->
      <div
        v-else-if="spacesReady && !spacesList.error.value && currentSpaceEmpty"
        class="bl-hint bl-scope-note bl-empty-space-note"
        role="status"
      >
        <span>空间「{{ currentSpaceName }}」里还没有项目，所以这里看不到卡片。其他项目下的工单在左上角「空间」切过去就能看到。</span>
      </div>

      <div v-if="error" class="bl-error" role="alert">
        <span class="bl-error-text">加载失败：{{ errorText(error) }}</span>
        <n-button size="small" @click="reload">重试</n-button>
      </div>

      <p v-else-if="loading && !rows.length" class="bl-state" role="status">
        正在加载看板…
      </p>

      <BanliOverview
        v-else-if="view === 'overview'"
        v-bind="overviewProps"
        :status-saving="overviewSaving.status"
        :owner-saving="overviewSaving.owner"
        @set-owner="setOwner"
        @set-status="setBoardStatus"
      />

      <BanliBoard
        v-else-if="view === 'board'"
        :rows="rows"
        :pending-ids="pendingIds"
        :errors="cardErrors"
        :show-project="scopeId === 'all'"
        @open="openDetail"
        @add="openCreate"
        @advance="advance"
        @reject="openReject"
        @undo="openUndo"
      />

      <BanliTable
        v-else
        :rows="tableRows"
        :show-project="scopeId === 'all'"
        :table-config="tableConfig"
        :table-id="tableId"
        @open="openDetail"
        @add="openCreate"
        @undo="openUndo"
        @config-change="saveTableConfig"
      />
    </div>

    <FollowUpModal
      v-model:show="detailOpen"
      :item="currentItem"
      :project-name="currentItem?.project_name || ''"
      @changed="reload"
      @switch-item="onSwitchItem"
    />
    <CreateFollowUpModal
      v-model:show="createOpen"
      :default-project-id="createProjectId"
      :space-id="createSpaceId"
      :space-name="currentSpaceName"
      :space-projects="spaceProjects"
      :default-requirement-id="defaultRequirementId"
      @created="onCreated"
    />
    <UndoFollowUpModal v-model:show="undoModal" :target="undoTarget" @undone="reload" />
    <RejectFollowUpModal
      v-model:show="rejectOpen"
      :target="rejectTarget"
      @rejected="onRejected"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useUndoFollowUp } from '../composables/useUndoFollowUp.js'
import { FOLLOW_UP_STATUSES, canTransition, runTransition } from '../followUpState.js'
import BanliOverview from '../components/banli/BanliOverview.vue'
import BanliBoard from '../components/banli/BanliBoard.vue'
import BanliTable from '../components/banli/BanliTable.vue'
import FollowUpModal from '../components/FollowUpModal.vue'
import CreateFollowUpModal from '../components/CreateFollowUpModal.vue'
import UndoFollowUpModal from '../components/UndoFollowUpModal.vue'
import RejectFollowUpModal from '../components/RejectFollowUpModal.vue'
import { currentUser } from '../auth.js'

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
// 卡片级筛选（关键词 / 负责人 / 我的工作）只在看板与表格显示：
// 概览按整个范围取数，不显示「筛选后 X 张」以免误解。
const showWorkFilters = computed(() => view.value === 'board' || view.value === 'table')

// ---- 空间 / 项目：筛选条上的两类过滤，默认落在「我所属第一个空间的第一个项目」 ----
// 口径（用户定的）：
//   · 空间默认 = 当前账号所属的第一个空间；
//   · 项目默认 = 这个空间里的第一个项目；
//   · 换空间时项目跟着回到新空间的第一个项目（旧项目不在新空间里）。
// 不写进 URL 也能算出来，所以默认值不走「自动补写 query」：就地推出来，
// 用户选了以后才落 query（可分享、可后退）。
const spaceId = computed(() => {
  const q = String(route.query.space || '')
  if (q) return q
  // 链接里只带了 project 时（老链接 / 分享）：归到包含它的那个空间，
  // 不然上面显示的空间和下面的项目对不上。
  const p = String(route.query.project || '')
  if (p && p !== 'all') {
    const owner = mySpaces.value.find((s) => (s.projects || []).some((x) => x.id === p))
    if (owner) return owner.id
    // 项目不在我加入的空间里（比如从项目详情直接打开看板）：
    // 用项目自己的 space_id，避免页面上的空间与项目对不上
    const row = projects.value.find((x) => x.id === p)
    if (row?.space_id) return row.space_id
  }
  return mySpaces.value[0]?.id || ''
})

const spaceProjects = computed(() => {
  const sp = mySpaces.value.find((s) => s.id === spaceId.value)
  return sp ? sp.projects || [] : []
})

const scopeId = computed({
  get: () => {
    const p = String(route.query.project || '')
    if (p) return p
    return spaceProjects.value[0]?.id || 'all'
  },
  set: (v) => router.replace({ query: { ...route.query, project: v || undefined } }),
})

const spaceValue = computed({
  get: () => spaceId.value || null,
  set: (v) => {
    // 换空间：项目置空，由 scopeId 的计算回落到新空间的第一个项目
    const { project: _drop, ...rest } = route.query
    router.replace({ query: { ...rest, space: v || undefined } })
  },
})

function setView(key) {
  if (view.value === key) return
  router.replace({ query: { ...route.query, view: key } })
}

// 页签键盘导航（WAI-ARIA tabs pattern：左右方向键切换、Home/End 跳首尾）
const tabRefs = []
function setTabRef(el, i) {
  if (el) tabRefs[i] = el
}
function onTabKeydown(e, i) {
  const keys = { ArrowRight: 1, ArrowLeft: -1 }
  let target = null
  if (e.key in keys) target = (i + keys[e.key] + TABS.length) % TABS.length
  else if (e.key === 'Home') target = 0
  else if (e.key === 'End') target = TABS.length - 1
  if (target === null) return
  e.preventDefault()
  setView(TABS[target].key)
  tabRefs[target]?.focus()
}

// ---- 数据：同一看板范围的工单 + 我所在的空间 + 项目列表 + 单项目概览 ----

// 空间 / 项目的选项只取「我所属的空间」：普通成员不是管理员，拿不到空间页的数据
const spacesList = useAsyncList((signal) => api.mySpaces({ signal }))
const mySpaces = computed(() => spacesList.data.value || [])
// 空间没拿到之前不先发一笔「全部项目」的工单请求，免得首页闪一下全部数据
const spacesReady = computed(
  () => spacesList.data.value != null || Boolean(spacesList.error.value),
)

const rowsList = useAsyncList((signal) => {
  if (!spacesReady.value) return Promise.resolve([])
  // 范围两档，语义不混：
  //   · 选了单个项目 → 只要这个项目的工单；
  //   · 「本空间全部项目」→ 带 space_id，只要这个空间里项目的工单
  //     （以前这里不带任何参数，页头写「空间 A」、数据却是全库，范围对不上）；
  //   · 没加入任何空间时 → 才是不带参数的「全部」。
  if (scopeId.value !== 'all') {
    return api.followUps({ project_id: scopeId.value }, { signal })
  }
  return api.followUps(spaceId.value ? { space_id: spaceId.value } : {}, { signal })
})
const projectsList = useAsyncList((signal) => api.projects({ signal }))
const ovList = useAsyncList((signal) =>
  scopeId.value === 'all' ? Promise.resolve(null) : api.projectOverview(scopeId.value, { signal }),
)

// 项目 1:1 表格：选了具体项目时读它的配对表格（table_id 持久化配置），
// 行直接取同一批 rows（看板与表格同源，卡片与表格行按 id 一一对应）。
const tableState = useAsyncList((signal) =>
  scopeId.value === 'all' ? Promise.resolve(null) : api.projectTable(scopeId.value, { signal }),
)
const tableConfig = computed(() => tableState.data.value)
const tableId = computed(() => tableState.data.value?.id || '')
const tableRows = computed(() => rows.value)

async function saveTableConfig(cfg) {
  if (!tableId.value || scopeId.value === 'all') return
  try {
    await api.updateProjectTable(scopeId.value, cfg)
  } catch (e) {
    notify.error(e)
  }
}

const rawRows = computed(() => rowsList.data.value || [])
const projects = computed(() => projectsList.data.value || [])
const overview = computed(() => ovList.data.value)

/** 关联负责人时的候选人（启用的人都能当看板负责人） */
const userList = useAsyncList((signal) => api.adminUsers({ signal }))
const users = computed(() => userList.data.value || [])

// ---- 筛选（关键词 / 负责人）：视图共用，状态落在 URL query 上。
// 看板与表格不再是两套筛选，刷一下、发个链接，看到的是同一批卡片。
// 空间与项目不是「筛选到全部里再去掉」，它们是范围本身（scopeId / spaceId）。 ----
const FILTER_KEYS = ['q', 'assignee']

// q 是 input：空值用 ''；assignee 是 n-select：空值必须用 null，
// 传 '' 会被 naive-ui 当成「已选中空字符串」而藏起 placeholder（看起来像个空白框）。
const filters = reactive({ q: '', assignee: null })
for (const k of FILTER_KEYS) {
  const v = route.query[k]
  filters[k] = v != null && v !== '' ? String(v) : k === 'assignee' ? null : ''
}

watch(filters, () => {
  const next = { ...route.query }
  for (const k of FILTER_KEYS) next[k] = filters[k] || undefined
  router.replace({ query: next })
})
watch(
  () => route.query,
  (rq) => {
    for (const k of FILTER_KEYS) {
      const v = String(rq[k] || '')
      const nextVal = v || (k === 'assignee' ? null : '')
      if (nextVal !== filters[k]) filters[k] = nextVal
    }
  },
)

const hasFilter = computed(
  () => FILTER_KEYS.some((k) => filters[k]) || myScope.value === 'mine' || Boolean(defaultRequirementId.value),
)

// ---- 「我的工作」：打开看板第一眼要看到的那几张 ----
// 为什么不能只靠「负责人」下拉：那是四个筛选里的一个，用户得先知道
// 自己叫什么、再开下拉、再选自己。各角色要看的不是同一批：
//   研发 = 自己负责且未做完；验收人 = 等自己确认的；PM/管理员 = 没人认领的。
// 用一个 ?mine=1 夹具表达，不新增接口，刷新 / 分享 / 后退都还在。
const myScope = computed(() => (route.query.mine === '1' ? 'mine' : ''))

const myScopeSpec = computed(() => {
  const role = currentUser.value?.role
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

/** 命中数不受当前筛选影响：数字随筛选跳，用户就不信它了 */
const myWork = computed(() => {
  const spec = myScopeSpec.value
  if (!spec) return null
  const hit = rawRows.value.filter((r) => {
    if (!spec.status.includes(r.status)) return false
    if (spec.assigneeId === '__none__') return !r.assignee_id
    if (spec.assigneeId) return r.assignee_id === spec.assigneeId
    return true
  })
  // 一个都没有就不露这个入口（恒为 0 的按钮是摆设）；
  // 但已经打开时不能隐藏，否则用户关不掉它。
  if (!hit.length && !myScope.value) return null
  return { count: hit.length, note: spec.note, label: spec.label }
})

function toggleMine() {
  router.replace({ query: { ...route.query, mine: myScope.value ? undefined : '1' } })
}

function clearFilters() {
  filters.q = ''
  filters.assignee = null
  router.replace({ query: { ...route.query, mine: undefined, requirement: undefined } })
}

function uniqueOptions(key) {
  const seen = new Set()
  for (const r of rawRows.value) {
    const v = String(r[key] || '').trim()
    if (v) seen.add(v)
  }
  return [...seen].sort((a, b) => a.localeCompare(b, 'zh')).map((v) => ({ label: v, value: v }))
}

const assigneeOptions = computed(() => uniqueOptions('assignee_name'))

const rows = computed(() => {
  const kw = filters.q.trim().toLowerCase()
  const spec = myScope.value === 'mine' ? myScopeSpec.value : null
  return rawRows.value.filter((r) => {
    if (spec) {
      if (!spec.status.includes(r.status)) return false
      if (spec.assigneeId === '__none__') {
        if (r.assignee_id) return false
      } else if (spec.assigneeId && r.assignee_id !== spec.assigneeId) return false
    }
    if (kw && !`${r.code || ''} ${r.title || ''}`.toLowerCase().includes(kw)) return false
    if (filters.assignee && r.assignee_name !== filters.assignee) return false
    if (defaultRequirementId.value && r.requirement_id !== defaultRequirementId.value) return false
    return true
  })
})

const loading = computed(() => rowsList.loading.value || projectsList.loading.value || !spacesReady.value)
const error = computed(
  () =>
    rowsList.error.value ||
    projectsList.error.value ||
    ovList.error.value ||
    spacesList.error.value ||
    null,
)

function reload() {
  // 返回 Promise：新建 / 纠错后要在数据落地之后再按 id 找行（否则 await 立刻返回、列表还是旧的）
  return Promise.all([
    rowsList.run(),
    projectsList.run(),
    ovList.run(),
    tableState.run(),
    userList.run(),
  ])
}

// ---- 看板概览上的两处可写设置：负责人关联、状态四档 ----
// 权限不在前端判：按钮显不显示看 permissions，真点下去后端还会再判一次（403）。
const overviewSaving = reactive({ owner: false, status: false })
async function setOwner(pmId) {
  if (overviewSaving.owner) return
  overviewSaving.owner = true
  try {
    await api.setBoardOwner(scopeId.value, pmId)
    notify.success('已关联负责人')
    await reload()
  } catch (e) {
    notify.error(e)
  } finally {
    overviewSaving.owner = false
  }
}

async function setBoardStatus(status) {
  if (overviewSaving.status) return
  overviewSaving.status = true
  try {
    await api.setBoardStatus(scopeId.value, status)
    notify.success(`看板状态 → ${status}`)
    await reload()
  } catch (e) {
    notify.error(e)
  } finally {
    overviewSaving.status = false
  }
}

spacesList.run()
onMounted(reload)
// 空间列表回来才发工单请求（见 rowsList 里的 spacesReady）
watch([spacesReady, scopeId, spaceId], reload)

const spaceOptions = computed(() => {
  const opts = mySpaces.value.map((s) => ({ label: s.name, value: s.id }))
  // 老链接带了空间 id 但不在我所属的空间里：补一个占位选项，避免 n-select 显示原始 UUID
  if (spaceId.value && spaceId.value !== 'all' && !opts.some((o) => o.value === spaceId.value)) {
    opts.push({ label: '链接里的空间（我未加入）', value: spaceId.value })
  }
  return opts
})

// 项目选项 = 当前空间里的项目（一个空间都没有时就露出全部项目，至少能用）；
// 「全部项目」留着，跨项目对比（概览）还得靠它。
const projectOptions = computed(() => {
  const inSpace = spaceProjects.value
  const list = inSpace.length ? inSpace : projects.value
  // 「全部」这一项的范围随空间变：选了空间就是「本空间全部项目」（请求带 space_id），
  // 没加入任何空间时才是真正的全部。标题写的就是取数的范围，不写含糊话。
  const allLabel = spaceId.value ? '本空间全部项目' : '全部项目'
  return [
    { label: allLabel, value: 'all' },
    ...(scopeId.value !== 'all' && list.length === 0
      ? [{ label: '（当前空间暂无其他项目）', value: '__empty__', disabled: true }]
      : []),
    ...list.map((p) => ({ label: p.name, value: p.id })),
    // 链接里的项目不属于当前空间时，至少把它作为选项补上，别在框里显示 UUID
    ...(scopeId.value !== 'all' && !list.some((p) => p.id === scopeId.value)
      ? [
          {
            label: projects.value.find((p) => p.id === scopeId.value)?.name || '链接里的项目',
            value: scopeId.value,
          },
        ]
      : []),
  ]
})

const scopeLabel = computed(() => {
  if (scopeId.value === 'all') return spaceId.value ? '本空间全部项目' : '全部项目'
  const hit =
    spaceProjects.value.find((p) => p.id === scopeId.value) ||
    projects.value.find((p) => p.id === scopeId.value)
  return hit?.name || '项目'
})

// ---- 概览视图的数据（单项目读 overview 接口；全部项目是项目列表求和） ----

const stats = computed(() => {
  const byStatus = Object.fromEntries(FOLLOW_UP_STATUSES.map((s) => [s, 0]))
  for (const r of rawRows.value) {
    if (byStatus[r.status] != null) byStatus[r.status] += 1
  }
  return {
    total: rawRows.value.length,
    closed: byStatus['已关闭'] || 0,
    byStatus,
  }
})

const overviewProps = computed(() => {
  if (scopeId.value === 'all') {
    // 跨项目时的项目清单也要收在空间里：spaceProjects 只有 {id,name}，
    // 健康度字段要从 /api/projects 那份里挑，否则合出来全是 0。
    const inSpace = spaceId.value
      ? new Set(spaceProjects.value.map((p) => p.id))
      : null
    const list = inSpace ? projects.value.filter((p) => inSpace.has(p.id)) : projects.value
    return {
      stats: stats.value,
      name: spaceId.value ? '本空间全部项目' : '全部项目',
      createdAt: '',
      pmId: null,
      pmName: '',
      spaceName: '',
      spaceCreatorName: '',
      boardStatus: '暂无状态',
      // 跨项目不是一张看板本身：空间、状态、负责人只属于单张看板
      canSetOwner: false,
      canSetStatus: false,
      stage: '',
      users: [],
      activity: [],
      // 跨项目没有「起止时间」这个单项目口径
      startDate: null,
      endDate: null,
      description: inSpace
        ? `本空间全部项目：汇总这个空间里 ${list.length} 个项目的工单。选择单个项目可查看状态、负责人和起止时间。`
        : `跨项目看板：汇总 ${list.length} 个项目的工单。选择单个项目可查看空间、状态、负责人和起止时间。`,
      health: {
        open_high_severity: list.reduce((n, p) => n + (p.open_high_severity || 0), 0),
        overdue_milestones: list.reduce((n, p) => n + (p.overdue_milestones || 0), 0),
        stay_days: null,
      },
    }
  }
  const ov = overview.value
  const p = ov?.project || {}
  const perms = ov?.permissions || {}
  return {
    stats: stats.value,
    name: p.name || scopeLabel.value,
    createdAt: p.created_at || '',
    pmId: p.pm_id || null,
    pmName: p.pm_name || '',
    spaceName: p.space_name || '',
    spaceCreatorName: ov?.space?.creator_name || '',
    boardStatus: p.board_status || '暂无状态',
    canSetOwner: Boolean(perms.can_set_owner),
    canSetStatus: Boolean(perms.can_set_status),
    stage: ov?.stage || '',
    users: users.value.map((u) => ({ id: u.id, name: u.name })),
    activity: ov?.activity || [],
    startDate: p.start_date || '',
    endDate: p.end_date || '',
    description: p.description || '',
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

/** 纠错生成新行后，详情弹窗切到新有效行（旧行已作废，再改会分叉） */
async function onSwitchItem(newId) {
  await reload()
  const hit = rawRows.value.find((r) => r.id === newId)
  if (hit) {
    detailRow.value = hit
  }
}

// ---- 新建卡片 ----

const createOpen = ref(false)
const createTarget = ref('待处理')
/** 允许直接建成的初始列：待处理 / 处理中 / 待确认（逐级推进可达） */
const CREATE_TARGETS = ['待处理', '处理中', '待确认']

function openCreate(status) {
  const target = status || '待处理'
  // 终态列没有「添加卡片」入口（`BanliBoard` 已隐藏）；这里再挡一道：
  // 新工单不能凭空落成已关闭——那样会补走一条验收链路，把口径弄脏。
  if (!CREATE_TARGETS.includes(target)) {
    notify.warning('新工单不能直接建成「已关闭」，先登记，再逐级处理与复验')
    return
  }
  createTarget.value = target
  createOpen.value = true
}

const createProjectId = computed(() => (scopeId.value === 'all' ? '' : scopeId.value))
const defaultRequirementId = computed(() => String(route.query.requirement || ''))
const requirementFilterLabel = computed(() => {
  if (!defaultRequirementId.value) return ''
  const hit = rawRows.value.find((r) => r.requirement_id === defaultRequirementId.value)
  return hit?.requirement_title || ''
})
/** 当前看板的空间范围（「本空间全部项目」或选中具体项目所在的空间） */
const createSpaceId = computed(() => spaceId.value || '')
const currentSpaceName = computed(() => {
  const sp = mySpaces.value.find((s) => s.id === createSpaceId.value)
  return sp?.name || ''
})
/** 选了一个具体空间、但这个空间里一个项目都没有 */
const currentSpaceEmpty = computed(
  () => Boolean(spaceId.value) && spaceId.value !== 'all' && spaceProjects.value.length === 0,
)

async function onCreated(res) {
  const id = res?.follow_up_id || res?.id
  const createdProjectId = res?.project_id || ''

  // 如果新建项目前空间里没有项目，URL 上 scopeId 还是 'all'：
  // 保持「本空间全部项目」即可看到新卡片（rowsList 会按 space_id 重新拉）。
  // 先刷空间与项目列表（新建的项目会影响 spaceProjects 与概览），再刷工单。
  await spacesList.run()
  await projectsList.run()
  await Promise.all([rowsList.run(), ovList.run()])

  // 接口返回 { follow_up_id, code, status }；从刚拉回的列表里按 id 找完整行。
  // 兜底：若当前筛选（关键词/负责人）把它滤掉了，直接拉这条工单对应的列表兜底，
  // 保证详情弹窗一定能打开，而不是像没建上一样什么反馈都没有。
  let item = rawRows.value.find((r) => r.id === id)
  const target = createTarget.value
  if (!item && target && target !== '待处理') {
    item = {
      id,
      code: res?.code || '',
      status: '待处理',
      assignee_id: currentUser.value?.user_id || null,
      project_id: createdProjectId || null,
    }
  }
  if (target && target !== '待处理' && item) {
    // 列底「添加卡片」承诺落在那一列：沿状态机一步步走过去（待处理→处理中→待确认）。
    const path = {
      处理中: ['处理中'],
      待确认: ['处理中', '待确认'],
    }[target] || []
    let cur = item
    for (const next of path) {
      if (!canTransition(cur.status, next)) break
      try {
        await runTransition(cur.status, next, api, cur.id)
        cur = { ...cur, status: next }
      } catch (e) {
        notify.error(e)
        break
      }
    }
    await rowsList.run()
    item = rawRows.value.find((r) => r.id === id) || { ...cur, status: target }
  }
  if (item) {
    openDetail(item)
    return
  }
  if (id) {
    // 有 id 但不在当前筛选结果里：至少给出明确提示并清掉当前卡片筛选
    filters.q = ''
    filters.assignee = null
    await rowsList.run()
    item = rawRows.value.find((r) => r.id === id)
    if (item) openDetail(item)
  }
}

// ---- 撤销上一次移动（拖错列 / 点错按钮都退得回来） ----
const { undoModal, undoTarget, openUndo } = useUndoFollowUp(() => reload())

// ---- 打回（复验不通过）：要写原因、要提醒重开次数 +1，所以走确认弹窗 ----
const rejectOpen = ref(false)
const rejectTarget = ref(null)

function openReject(item) {
  rejectTarget.value = item
  rejectOpen.value = true
}

async function onRejected() {
  await reload()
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
