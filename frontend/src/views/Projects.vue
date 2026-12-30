<template>
  <div>
    <header class="yz-page-head">
      <div class="yz-page-head__main">
        <h2 id="page-title" class="yz-page-head__title">项目</h2>
        <!-- 判定基准写在界面上（不是只写在文档里）：没有它，「停留天数」只是个数字，
             用户判断不了自己的项目算不算卡住（A6-1）。 -->
        <p class="yz-page-head__sub">
          一屏看清每个项目卡在哪。超过 {{ STALL_DAYS }} 天没动静算「停滞」。
        </p>
      </div>
      <div class="yz-page-head__actions">
        <YzButton :loading="loading" @click="reload">刷新</YzButton>
        <YzButton v-if="canCreate" variant="primary" @click="openCreate">建项目</YzButton>
      </div>
    </header>

    <!-- 项目台账摘要：点击任意卡片即按该口径筛选（工作台入口，不是静态展示） -->
    <ProjectsKpiStrip
      :rows="allRows"
      :mine-only="mineOnly"
      :all-active="!hasActiveFilters"
      :risk-active="isKpiActive('risk')"
      :off-track-active="boardStatusFilter === '偏离进度'"
      @toggle-mine="mineOnly = !mineOnly"
      @pick-all="applyKpi('all')"
      @pick-risk="applyKpi('risk')"
      @pick-off-track="toggleBoardStatus('偏离进度')"
    />

    <ProjectsFilterBar
      v-model:name-filter="nameFilter"
      v-model:pm-filter="pmFilter"
      v-model:space-filter="spaceFilter"
      :pm-options="pmOptions"
      :space-options="spaceOptions"
      :hit-count="rows.length"
      :has-active-filters="hasActiveFilters"
      @clear="clearFilters"
    />

    <ProjectsActiveFilters :chips="activeFilterChips" @clear="clearFilters" />

    <div v-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="yz-note yz-note--inline">（当前显示的是上一次的数据）</span>
      <YzButton size="sm" @click="reload">重试</YzButton>
    </div>

    <YzSpinner :show="loading" :delay="SPIN_DELAY_MS">
      <div class="yz-table-panel">
        <vxe-table
          ref="projectsTable"
          class="projects-table"
          show-overflow="title"
          :data="rows"
          :height="tableHeight"
          @cell-click="onCellClick"
        >
          <template #empty>
            <EmptyState
              :title="emptyTitle"
              :description="emptyDesc"
              :action-label="hasActiveFilters ? '清除筛选' : ''"
              @action="clearFilters"
            />
          </template>
          <vxe-column field="name" title="项目名" min-width="190">
            <template #default="{ row }">
              <span class="yz-cell-person">
                <span class="yz-cell-avatar yz-cell-avatar--accent" aria-hidden="true">
                  {{ projectInitial(row.name) }}
                </span>
                <span class="yz-cell-main">{{ row.name }}</span>
              </span>
            </template>
          </vxe-column>
          <vxe-column field="pm_name" title="负责人" width="128">
            <template #default="{ row }">
              <span v-if="row.pm_name" class="yz-cell-person" :title="row.pm_name">
                <span class="yz-cell-avatar" aria-hidden="true">{{ projectInitial(row.pm_name) }}</span>
                <span class="yz-cell-main">{{ row.pm_name }}</span>
              </span>
              <span v-else class="yz-note yz-note--inline">未指定</span>
            </template>
          </vxe-column>
          <vxe-column field="board_status" title="看板状态" width="128">
            <template #header>
              <span title="项目负责人维护的进度状态：暂无状态 / 正常进度 / 存在风险 / 偏离进度">看板状态</span>
            </template>
            <template #default="{ row }">
              <BoardStatusPill :status="row.board_status" />
            </template>
          </vxe-column>
          <vxe-column
            field="open_high_severity"
            title="高优先级问题没关"
            width="124"
            align="right"
            header-class-name="sort-th sort-th-open_high_severity"
          >
            <template #header>
              <ProjectsSortHead
                label="高优先级问题没关"
                field="open_high_severity"
                align="right"
                :sort-by="sortBy"
                :order="sortOrder"
                @toggle="toggleSort"
              />
            </template>
            <template #default="{ row }">
              <span class="yz-risk-num" :class="{ 'yz-risk-num--danger': row.open_high_severity > 0 }">
                {{ numCell(row.open_high_severity) }}
              </span>
            </template>
          </vxe-column>
          <vxe-column
            field="overdue_milestones"
            title="逾期里程碑"
            width="108"
            align="right"
            header-class-name="sort-th sort-th-overdue_milestones"
          >
            <template #header>
              <ProjectsSortHead
                label="逾期里程碑"
                field="overdue_milestones"
                align="right"
                :sort-by="sortBy"
                :order="sortOrder"
                @toggle="toggleSort"
              />
            </template>
            <template #default="{ row }">
              <span class="yz-risk-num" :class="{ 'yz-risk-num--warn': row.overdue_milestones > 0 }">
                {{ numCell(row.overdue_milestones) }}
              </span>
            </template>
          </vxe-column>
          <vxe-column
            field="stay_days"
            title="停留天数"
            width="120"
            align="right"
            header-class-name="sort-th sort-th-stay_days"
          >
            <template #header>
              <ProjectsSortHead
                label="停留天数"
                field="stay_days"
                align="right"
                :sort-by="sortBy"
                :order="sortOrder"
                @toggle="toggleSort"
              />
            </template>
            <template #default="{ row }">
              <span v-if="isStalled(row.stay_days)" class="yz-risk-num yz-risk-num--warn yz-stay-stalled">
                {{ daysCell(row.stay_days) }} · 停滞
              </span>
              <span v-else class="tabular-nums">{{ daysCell(row.stay_days) }}</span>
            </template>
          </vxe-column>
          <vxe-column
            field="last_activity_at"
            title="最近更新"
            min-width="146"
            header-class-name="sort-th sort-th-last_activity_at"
          >
            <template #header>
              <ProjectsSortHead
                label="最近更新"
                field="last_activity_at"
                :sort-by="sortBy"
                :order="sortOrder"
                @toggle="toggleSort"
              />
            </template>
            <template #default="{ row }">
              <span class="tabular-nums">{{ formatDateTime(row.last_activity_at) }}</span>
            </template>
          </vxe-column>
          <vxe-column title="操作" width="80">
            <template #default="{ row }">
              <div class="yz-action-cell">
                <YzButton size="sm" variant="ghost" @click.stop="openDetail(row)">详情</YzButton>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
      </div>
    </YzSpinner>

    <CreateProjectModal
      v-model:show="createModal"
      :users="pmList"
      :spaces="mySpaceList"
      :me-name="me?.name || ''"
      @created="reload"
    />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import EmptyState from '../components/EmptyState.vue'
import BoardStatusPill from './projects/BoardStatusPill.vue'
import CreateProjectModal from './projects/CreateProjectModal.vue'
import ProjectsActiveFilters from './projects/ProjectsActiveFilters.vue'
import ProjectsFilterBar from './projects/ProjectsFilterBar.vue'
import ProjectsKpiStrip from './projects/ProjectsKpiStrip.vue'
import ProjectsSortHead from './projects/ProjectsSortHead.vue'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import { isStalled, STALL_DAYS } from '../utils/health.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'
import YzButton from '../components/ui/YzButton.vue'
import YzSpinner from '../components/ui/YzSpinner.vue'

const route = useRoute()
const router = useRouter()

/**
 * 筛选与排序写 URL query：返回列表时筛选条件还在。
 *
 * 筛选是**双向绑定**的 —— URL 是唯一真相，界面跟着 URL 走。
 *
 * 之前是「只写不读」：filters 在 setup 时从 route.query 读一次，
 * 之后 watch 把改动写回 URL，但 URL 再变（比如浏览器后退、
 * 或者直接改地址栏进 /projects?stage=验收中）时 filters 不跟着变。
 * 症状是：界面上显示的还是上一次的筛选，URL 却是新的 ——
 * 浏览器后退后 URL 与界面不一致，用户看到的表格和地址栏对不上。
 *
 * 改成 computed 的 get/set（和度量页、验收页、快速跟进页同一范式）：
 * get 从 URL 读，set 写回 URL。界面永远跟着 URL 走，没有第二份真相。
 */

/** 批量写 URL query；空值直接从 query 中移除，避免留下 `?stage=`。 */
function setQuery(patch) {
  const query = { ...route.query, ...patch }
  for (const key of Object.keys(query)) {
    if (query[key] === undefined || query[key] === null || query[key] === '') {
      delete query[key]
    }
  }
  router.replace({ query })
}

/** 筛选项各自一个 computed：模板的 v-model 要的是可写的单值。 */
/** 项目名称：模糊匹配（输入片段，不分大小写）。 */
const nameFilter = computed({
  get: () => route.query.q || null,
  set: (v) => setQuery({ q: v || undefined }),
})
/** 空间：按空间名字筛（选项从项目行里取，非管理员不查 /api/spaces）。 */
const spaceFilter = computed({
  get: () => route.query.space || null,
  set: (v) => setQuery({ space: v || undefined }),
})
const boardStatusFilter = computed({
  get: () => route.query.status || null,
  set: (v) => setQuery({ status: v || undefined }),
})
const pmFilter = computed({
  get: () => route.query.pm || null,
  set: (v) => setQuery({ pm: v || undefined }),
})
const riskFilter = computed({
  get: () => route.query.risk || 'all',
  set: (v) => setQuery({ risk: v && v !== 'all' ? v : undefined }),
})
/**
 * 「只看我接手的项目」。
 *
 * 列表页原本只有「PM」一列，研发打开看到的是全部项目 —— 要知道自己手上
 * 那几个卡在哪，得一个个点进去。研发最常问的就是「我接的项目现在怎样」，
 * 把它做成一张可点的卡比让他们自己去筛 PM 列快得多。
 */
const mineOnly = computed({
  get: () => route.query.mine === '1',
  set: (v) => setQuery({ mine: v ? '1' : undefined }),
})

/**
 * 排序状态只读：排序由表头按钮直接写 URL（一次 replace 改两个 query），
 * 所以这里不需要 setter。写成 computed 而不是普通 ref，是为了让 URL 变化时
 * defaultSort 跟着变 —— 浏览器后退到上一个排序视图时，表格的排序也回去。
 */
const sortBy = computed(() => route.query.sort || '')
const sortOrder = computed(() => route.query.order || null)

const { data, loading, error, stale, run } = useAsyncList((signal) =>
  api.projects({ signal })
)

const me = ref(null)
const pmList = ref([])
const createModal = ref(false)
const mySpaceList = ref([])

/** 只有管理员能建项目（后端会再校验一次；这里只是不给按钮） */
const canCreate = computed(
  () => me.value && (me.value.role === 'admin' || Boolean(me.value.is_admin))
)

/**
 * 负责人选项：优先用全量启用成员（建项目、筛选都用它），
 * 再把项目行上的负责人补进来兜底，防止接口还没回来时筛选下拉是空的。
 */
const pmOptions = computed(() => {
  const seen = new Map()
  for (const u of pmList.value) seen.set(u.id, u.name)
  for (const r of allRows.value) if (r.pm_id) seen.set(r.pm_id, r.pm_name || r.pm_id)
  return [...seen].map(([value, label]) => ({ label, value }))
})
/** 空间下拉：现有项目用到的空间名（去掉空值）。 */
const spaceOptions = computed(() => {
  const names = new Set()
  for (const r of allRows.value) if (r.space_name) names.add(r.space_name)
  return [...names].sort().map((n) => ({ label: n, value: n }))
})
const riskOptions = [
  { label: '全部', value: 'all' },
  { label: '高优先级问题没关', value: 'high' },
  { label: '里程碑逾期', value: 'overdue' },
  { label: `停滞（超过 ${STALL_DAYS} 天没动静）`, value: 'stalled' },
  { label: '以上任意一项', value: 'any' },
]

const allRows = computed(() => data.value || [])

const rows = computed(() => {
  const filtered = allRows.value.filter((r) => {
    const q = (nameFilter.value || '').trim().toLowerCase()
    if (q && !(r.name || '').toLowerCase().includes(q)) return false
    if (spaceFilter.value && r.space_name !== spaceFilter.value) return false
    if (pmFilter.value && r.pm_id !== pmFilter.value) return false
    // 「只看我接手的」：后端给每行带了 i_take_it（当前负责人是不是我）。
    if (mineOnly.value && !r.i_take_it) return false
    if (riskFilter.value === 'high' && !(r.open_high_severity > 0)) return false
    if (riskFilter.value === 'overdue' && !(r.overdue_milestones > 0)) return false
    if (riskFilter.value === 'stalled' && !isStalled(r.stay_days)) return false
    if (
      riskFilter.value === 'any' &&
      !(r.open_high_severity > 0 || r.overdue_milestones > 0 || isStalled(r.stay_days))
    )
      return false
    return true
  })
  const field = sortBy.value
  if (!field) return filtered
  const dir = sortOrder.value === 'desc' ? -1 : 1
  return [...filtered].sort((a, b) => {
    const av = a[field]
    const bv = b[field]
    if (av == null && bv == null) return 0
    if (av == null) return 1
    if (bv == null) return -1
    if (typeof av === 'number' && typeof bv === 'number') return (av - bv) * dir
    return String(av).localeCompare(String(bv), 'zh') * dir
  })
})

// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: projectsTable } = useTableScroll(rows, 'projects')
// 表格高度：按真实表头/行高（40px）计算，行少不留底部空白，行多封顶 560 内滚；
// 空态给图标 + 标题 + 动作留出高度（200px）。
const tableHeight = computed(() =>
  rows.value.length ? tableHeightFor(rows.value, { row: 40, header: 40, min: 120 }) : 220
)

const emptyTitle = computed(() => {
  if (loading.value) return '正在加载项目…'
  if (error.value) return '加载失败'
  if (allRows.value.length) return '当前筛选下没有项目'
  return '还没有项目'
})
const emptyDesc = computed(() => {
  if (loading.value) return ''
  if (error.value) return '请点上方「重试」重新加载。'
  if (allRows.value.length) return '调整或清除筛选条件，查看全部项目。'
  return '点右上角「建项目」创建第一个，然后到项目详情里指派研发。'
})

/** 当前生效的筛选条件（用于 chips 与空态动作）。 */
const hasActiveFilters = computed(
  () =>
    Boolean(
      nameFilter.value ||
        spaceFilter.value ||
        boardStatusFilter.value ||
        pmFilter.value ||
        riskFilter.value !== 'all' ||
        mineOnly.value
    )
)

/** 顶部 KPI 卡当前是否处于选中态（与下拉/URL 同一套叠加条件）。 */
function isKpiActive(kind) {
  if (kind === 'all') return !hasActiveFilters.value
  if (kind === 'risk') return riskFilter.value === 'any'
  return false
}

/**
 * 点 KPI 卡：套用该口径的快捷筛选，**叠加**在其他条件之上（不悄悄清掉 PM/阶段）；
 * 再次点击同一张卡撤掉该条件。「全部项目」清空全部筛选。
 */
function applyKpi(kind) {
  if (kind === 'all') {
    clearFilters()
    return
  }
  if (kind === 'risk') {
    setQuery({ risk: riskFilter.value === 'any' ? undefined : 'any' })
  }
}

function toggleBoardStatus(status) {
  boardStatusFilter.value = boardStatusFilter.value === status ? null : status
}

function clearFilters() {
  setQuery({
    q: undefined,
    space: undefined,
    status: undefined,
    pm: undefined,
    risk: undefined,
    mine: undefined,
  })
}

const activeFilterChips = computed(() => {
  const chips = []
  if (nameFilter.value) {
    chips.push({
      key: 'q',
      label: `项目名称含「${nameFilter.value}」`,
      remove: () => setQuery({ q: undefined }),
    })
  }
  if (spaceFilter.value) {
    chips.push({
      key: 'space',
      label: `空间：${spaceFilter.value}`,
      remove: () => setQuery({ space: undefined }),
    })
  }
  if (mineOnly.value) {
    chips.push({
      key: 'mine',
      label: '只看我接手的',
      remove: () => setQuery({ mine: undefined }),
    })
  }
  if (boardStatusFilter.value) {
    chips.push({
      key: 'status',
      label: `看板状态：${boardStatusFilter.value}`,
      remove: () => setQuery({ status: undefined }),
    })
  }
  if (pmFilter.value) {
    const pm =
      pmList.value.find((u) => u.id === pmFilter.value) ||
      allRows.value.find((r) => r.pm_id === pmFilter.value)
    chips.push({
      key: 'pm',
      label: `负责人：${pm?.name || pm?.pm_name || pmFilter.value}`,
      remove: () => setQuery({ pm: undefined }),
    })
  }
  if (riskFilter.value !== 'all') {
    const opt = riskOptions.find((o) => o.value === riskFilter.value)
    chips.push({
      key: 'risk',
      label: `风险：${opt?.label || riskFilter.value}`,
      remove: () => setQuery({ risk: undefined }),
    })
  }
  return chips
})

function projectInitial(name) {
  return String(name || '').trim().charAt(0) || '·'
}

function numCell(cellValue) {
  return cellValue == null ? '—' : String(cellValue)
}
function daysCell(cellValue) {
  if (cellValue == null) return '—'
  return `${cellValue} 天`
}

function reload() {
  run()
}

function openDetail(row) {
  router.push(`/projects/${row.id}`)
}

function onCellClick({ row, column }) {
  if (column?.title === '操作') return
  openDetail(row)
}

/**
 * 排序状态写进 URL（刷新后保持同一排序视图）。
 *
 * 排序与筛选是同一个 URL，所以一次 replace 把两个 query 一起改 ——
 * 分两次改（先 sort 再 order）会触发两次导航，中间那次 URL 是不完整的。
 */
const DESC_FIRST_FIELDS = new Set(['open_high_severity', 'overdue_milestones'])

/** 点表头排序按钮：首点风险计数列默认降序，再点切升序，第三次恢复默认排序 */
function toggleSort(field) {
  if (sortBy.value !== field) {
    const order = DESC_FIRST_FIELDS.has(field) ? 'desc' : 'asc'
    router.replace({ query: { ...route.query, sort: field, order } })
    return
  }
  if (sortOrder.value !== 'desc') {
    router.replace({ query: { ...route.query, sort: field, order: 'desc' } })
    return
  }
  router.replace({ query: { ...route.query, sort: undefined, order: undefined } })
}

/** 给表头 th 同步 aria-sort（vxe 不会自己写这个属性）。 */
function syncSortAria() {
  const classes = {
    open_high_severity: 'sort-th-open_high_severity',
    overdue_milestones: 'sort-th-overdue_milestones',
    stay_days: 'sort-th-stay_days',
    last_activity_at: 'sort-th-last_activity_at',
  }
  for (const [field, cls] of Object.entries(classes)) {
    const th = document.querySelector(`.projects-table .${cls}`)
    if (!th) continue
    const active = sortBy.value === field
    th.setAttribute(
      'aria-sort',
      active ? (sortOrder.value === 'asc' ? 'ascending' : 'descending') : 'none'
    )
  }
}

watch([sortBy, sortOrder], () => nextTick(syncSortAria))
watch(rows, () => nextTick(syncSortAria))

async function loadMe() {
  try {
    me.value = await api.me()
    pmList.value = await api.users()
    mySpaceList.value = await api.mySpaces()
  } catch {
    me.value = null
  }
}

async function openCreate() {
  createModal.value = true
  // 弹窗已经打开才补候选：接口慢的时候用户不用对着空下拉等
  try {
    if (!pmList.value.length) pmList.value = await api.users()
    mySpaceList.value = await api.mySpaces()
  } catch (e) {
    notify.error(e)
  }
}

watch(error, (e) => {
  if (e) notify.error(e)
})

onMounted(() => {
  run()
  loadMe()
  nextTick(syncSortAria)
})
</script>

<style scoped>
/* 表头单元格整格可点（排序按钮在 th 里，vxe 的 sort-config trigger=cell） */
.yz-table-panel :deep(.sort-th) {
  cursor: pointer;
}
.yz-table-panel :deep(.vxe-body--row) {
  cursor: pointer;
}

/* 人名 / 项目名单元格：头像 + 主文字一行 */
.yz-cell-person {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
}
.yz-cell-avatar {
  display: grid;
  place-items: center;
  flex: none;
  width: 1.5rem;
  height: 1.5rem;
  border: 1px solid var(--yz-line);
  border-radius: 50%;
  background: var(--yz-well);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-micro);
  font-weight: 600;
}
.yz-cell-avatar--accent {
  border-color: var(--yz-accent-tint-strong);
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
}
.yz-cell-main {
  min-width: 0;
  font-weight: 500;
  color: var(--yz-ink);
}

/* 风险计数：数字等宽；有值时用状态色，不用色块 */
.yz-risk-num {
  font-variant-numeric: tabular-nums;
  color: var(--yz-ink);
}
.yz-risk-num--danger {
  color: var(--yz-danger-strong);
  font-weight: 600;
}
.yz-risk-num--warn {
  color: var(--yz-pill-pending-fg);
  font-weight: 600;
}
.yz-stay-stalled {
  white-space: nowrap;
}
.yz-note--inline {
  margin: 0;
}
</style>
