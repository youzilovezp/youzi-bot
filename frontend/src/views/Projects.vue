<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">项目</h2>
        <!-- 判定基准写在界面上（不是只写在文档里）：没有它，「停留天数」只是个数字，
             用户判断不了自己的项目算不算卡住（A6-1）。 -->
        <p class="pm-page-sub">
          一屏看清每个项目卡在哪。超过 {{ STALL_DAYS }} 天没动静算「停滞」。
        </p>
      </div>
      <div class="pm-page-actions">
        <n-button :loading="loading" @click="reload">刷新</n-button>
        <n-button v-if="canCreate" type="primary" @click="openCreate">建项目</n-button>
      </div>
    </header>

    <!-- 项目台账摘要：点击任意卡片即按该口径筛选（工作台入口，不是静态展示） -->
    <div class="kpi-strip" role="group" aria-label="项目列表摘要（全局计数）">
      <!-- 「我接手的」放在最前：研发/PM 打开这一页，第一个要看的通常就是
           「我手上的那几个怎么样了」。没接手任何项目的人看不到这张卡
           （否则就是个恒为 0 的摆设）。 -->
      <button
        v-if="myProjectCount > 0"
        type="button"
        class="kpi kpi--button"
        :class="{ 'kpi--selected': mineOnly }"
        :aria-pressed="mineOnly"
        @click="mineOnly = !mineOnly"
      >
        <span class="kpi-label">我接手的</span>
        <span class="kpi-value">{{ myProjectCount }}</span>
        <span class="kpi-sub">我当前负责的项目</span>
      </button>
      <button
        type="button"
        class="kpi kpi--button"
        :class="{ 'kpi--selected': !hasActiveFilters }"
        :aria-pressed="!hasActiveFilters"
        @click="applyKpi('all')"
      >
        <span class="kpi-label">全部项目</span>
        <span class="kpi-value">{{ allRows.length }}</span>
        <span class="kpi-sub">含已验收的</span>
      </button>
      <button
        type="button"
        class="kpi kpi--button kpi--risk"
        :class="{ 'kpi--selected': isKpiActive('risk'), 'kpi--risk-alert': summary.risk > 0 }"
        :aria-pressed="isKpiActive('risk')"
        @click="applyKpi('risk')"
      >
        <span class="kpi-label">有风险的</span>
        <span class="kpi-value" :class="{ 'kpi-value--danger': summary.risk > 0 }">
          {{ summary.risk }}
        </span>
        <span class="kpi-sub">高优先级问题没关 · 里程碑逾期 · 停滞</span>
      </button>
      <button
        type="button"
        class="kpi kpi--button"
        :class="{ 'kpi--selected': isKpiActive('active') }"
        :aria-pressed="isKpiActive('active')"
        @click="applyKpi('active')"
      >
        <span class="kpi-label">在做的</span>
        <span class="kpi-value">{{ summary.active }}</span>
        <span class="kpi-sub">还没验收通过</span>
      </button>
      <button
        type="button"
        class="kpi kpi--button"
        :class="{ 'kpi--selected': isKpiActive('accepting') }"
        :aria-pressed="isKpiActive('accepting')"
        @click="applyKpi('accepting')"
      >
        <span class="kpi-label">等验收</span>
        <span class="kpi-value">{{ summary.accepting }}</span>
        <span class="kpi-sub">在等验收结论</span>
      </button>
    </div>

    <!-- 筛选条：项目名称（模糊）/ 负责人 / 空间（下拉）。
         阶段与风险不再做成下拉：顶部 KPI 卡是它们的快捷入口（等验收 → stage=验收中，
         有风险的 → risk=any），条件仍然写 URL、仍然有 chip 可撤。 -->
    <div class="filters pm-toolbar filter-card" role="search" aria-label="项目筛选">
      <div class="filter-item">
        <span class="field-label">项目名称</span>
        <n-input
          aria-label="按项目名称筛选（模糊）"
          v-model:value="nameFilter"
          clearable
          placeholder="输入名称片段"
          class="filter-name-input"
        />
      </div>
      <div class="filter-item">
        <span class="field-label">负责人</span>
        <n-select
          aria-label="按负责人筛选"
          v-model:value="pmFilter"
          :options="pmOptions"
          clearable
          filterable
          placeholder="全部负责人"
          class="filter-pm-select"
        />
      </div>
      <div class="filter-item">
        <span class="field-label">空间</span>
        <n-select
          aria-label="按空间筛选"
          v-model:value="spaceFilter"
          :options="spaceOptions"
          clearable
          placeholder="全部空间"
          class="filter-space-select"
        />
      </div>
      <div class="filters-hint">
        <span class="note">共 {{ rows.length }} 个项目符合当前筛选 · 顶部数字是全部项目的数</span>
      </div>
    </div>

    <div v-if="hasActiveFilters" class="active-filters" role="group" aria-label="当前筛选条件">
      <span v-for="chip in activeFilterChips" :key="chip.key" class="filter-chip">
        {{ chip.label }}
        <button
          type="button"
          class="filter-chip-x"
          :aria-label="`移除筛选：${chip.label}`"
          @click="chip.remove"
        >
          <svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" aria-hidden="true">
            <path d="M3 3l6 6M9 3 3 9" />
          </svg>
        </button>
      </span>
      <n-button size="small" quaternary @click="clearFilters">清除筛选</n-button>
    </div>

    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="note note--inline">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <n-spin :show="loading" :delay="SPIN_DELAY_MS">
      <div class="table-panel">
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
            <span class="cell-person">
              <span class="cell-avatar cell-avatar--accent" aria-hidden="true">
                {{ projectInitial(row.name) }}
              </span>
              <span class="cell-main">{{ row.name }}</span>
            </span>
          </template>
        </vxe-column>
        <vxe-column field="pm_name" title="负责人" width="128">
          <template #default="{ row }">
            <span v-if="row.pm_name" class="cell-person" :title="row.pm_name">
              <span class="cell-avatar" aria-hidden="true">{{ projectInitial(row.pm_name) }}</span>
              <span class="cell-main">{{ row.pm_name }}</span>
            </span>
            <span v-else class="note">未指定</span>
          </template>
        </vxe-column>
        <vxe-column field="board_status" title="看板状态" width="108">
          <template #header>
            <span title="负责人手工标注的进度表态（暂无状态 / 正常进度 / 存在风险 / 偏离进度），与右侧按验收轮次自动算出的当前阶段不同">看板状态</span>
          </template>
          <template #default="{ row }">
            <span class="bl-status" :class="boardStatusClass(row.board_status)">
              {{ row.board_status || '暂无状态' }}
            </span>
          </template>
        </vxe-column>
        <vxe-column field="stage" title="当前阶段" width="108">
          <template #header>
            <span title="按验收轮次与里程碑自动算出：没提交过验收为研发中，提交后进入验收中 / 返工中 / 已验收">当前阶段</span>
          </template>
          <template #default="{ row }">
            <span class="stage-pill" :class="`stage-pill--${row.stage}`">
              <i class="pm-dot" aria-hidden="true" />
              {{ row.stage || '—' }}
            </span>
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
            <button
              type="button"
              class="sort-head sort-head--right"
              :class="{ 'sort-head--active': sortBy === 'open_high_severity' }"
              @click.stop="toggleSort('open_high_severity')"
              :aria-label="sortAriaLabel('高优先级问题没关', 'open_high_severity')"
            >
              <span>高优先级问题没关</span>
              <svg class="sort-icon" viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <template v-if="sortBy !== 'open_high_severity'">
                  <path d="M3.4 4.6 6 2.1l2.6 2.5M8.6 7.4 6 9.9l-2.6-2.5" />
                </template>
                <path v-else-if="sortOrder === 'asc'" d="M3.4 7.4 6 4.8l2.6 2.6" />
                <path v-else d="M3.4 4.6 6 7.2l2.6-2.6" />
              </svg>
            </button>
          </template>
          <template #default="{ row }">
            <span
              class="risk-num"
              :class="{ 'risk-num--danger': row.open_high_severity > 0 }"
            >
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
            <button
              type="button"
              class="sort-head sort-head--right"
              :class="{ 'sort-head--active': sortBy === 'overdue_milestones' }"
              @click.stop="toggleSort('overdue_milestones')"
              :aria-label="sortAriaLabel('逾期里程碑', 'overdue_milestones')"
            >
              <span>逾期里程碑</span>
              <svg class="sort-icon" viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <template v-if="sortBy !== 'overdue_milestones'">
                  <path d="M3.4 4.6 6 2.1l2.6 2.5M8.6 7.4 6 9.9l-2.6-2.5" />
                </template>
                <path v-else-if="sortOrder === 'asc'" d="M3.4 7.4 6 4.8l2.6 2.6" />
                <path v-else d="M3.4 4.6 6 7.2l2.6-2.6" />
              </svg>
            </button>
          </template>
          <template #default="{ row }">
            <span
              class="risk-num"
              :class="{ 'risk-num--warn': row.overdue_milestones > 0 }"
            >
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
            <button
              type="button"
              class="sort-head sort-head--right"
              :class="{ 'sort-head--active': sortBy === 'stay_days' }"
              @click.stop="toggleSort('stay_days')"
              :aria-label="sortAriaLabel('停留天数', 'stay_days')"
            >
              <span>停留天数</span>
              <svg class="sort-icon" viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <template v-if="sortBy !== 'stay_days'">
                  <path d="M3.4 4.6 6 2.1l2.6 2.5M8.6 7.4 6 9.9l-2.6-2.5" />
                </template>
                <path v-else-if="sortOrder === 'asc'" d="M3.4 7.4 6 4.8l2.6 2.6" />
                <path v-else d="M3.4 4.6 6 7.2l2.6-2.6" />
              </svg>
            </button>
          </template>
          <template #default="{ row }">
            <span v-if="isStalled(row.stay_days)" class="risk-num risk-num--warn stay-stalled">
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
            <button
              type="button"
              class="sort-head"
              :class="{ 'sort-head--active': sortBy === 'last_activity_at' }"
              @click.stop="toggleSort('last_activity_at')"
              :aria-label="sortAriaLabel('最近更新', 'last_activity_at')"
            >
              <span>最近更新</span>
              <svg class="sort-icon" viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <template v-if="sortBy !== 'last_activity_at'">
                  <path d="M3.4 4.6 6 2.1l2.6 2.5M8.6 7.4 6 9.9l-2.6-2.5" />
                </template>
                <path v-else-if="sortOrder === 'asc'" d="M3.4 7.4 6 4.8l2.6 2.6" />
                <path v-else d="M3.4 4.6 6 7.2l2.6-2.6" />
              </svg>
            </button>
          </template>
          <template #default="{ row }">
            <span class="tabular-nums">{{ formatDateTime(row.last_activity_at) }}</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="80">
          <template #default="{ row }">
            <div class="action-cell">
              <n-button size="small" @click.stop="openDetail(row)">详情</n-button>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
      </div>
    </n-spin>

    <n-modal
      v-model:show="createModal"
      :mask-closable="false"
      :close-on-esc="!createHasContent"
      preset="card"
      :bordered="false"
      title="新建项目"
      class="pm-modal"
      :style="{ width: 'min(560px, 92vw)' }"
      @update:show="(v) => !v && requestCloseCreate()"
    >
        <p class="note">
          建完项目还要在「概览」里指派研发，研发才能提交验收。
        </p>
        <div class="field-row">
          <label class="field-label field-label--required" for="new-project-name">项目名</label>
          <n-input
            :input-props="{ id: 'new-project-name', 'aria-required': 'true' }"
            v-model:value="form.name"
            placeholder="如：官网改版"
            maxlength="200"
            @update:value="formError = ''"
          />
          <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>
        </div>
        <div class="field-row">
          <label class="field-label field-label--optional" for="new-project-desc">项目说明</label>
          <n-input
            :input-props="{ id: 'new-project-desc' }"
            v-model:value="form.description"
            type="textarea"
            :rows="2"
            placeholder="一句话说明项目目标"
          />
        </div>
        <div class="field-row">
          <span class="field-label field-label--optional">负责人</span>
          <n-select
            aria-label="指定负责人"
            v-model:value="form.pm_id"
            :options="pmSelectOptions"
            :placeholder="`不选默认你自己（${me?.name || '当前账号'}）`"
            filterable
            clearable
          />
          <p class="field-hint">不选就默认是你自己。「看板状态」由负责人在项目概览手工维护，「当前阶段」随验收自动变化。</p>
        </div>
        <div class="field-row">
          <span class="field-label field-label--optional">所属空间</span>
          <n-select
            aria-label="所属空间"
            v-model:value="form.space_id"
            :options="mySpaceOptions"
            placeholder="选择所属空间（不选则不归空间）"
            clearable
            filterable
          />
        </div>
      <template #footer>
        <div class="field-actions">
          <n-button :disabled="submitting" @click="requestCloseCreate">取消</n-button>
          <n-button
            type="primary"
            :loading="submitting"
            :disabled="submitting"
            @click="submitCreate"
          >
            建好项目
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import EmptyState from '../components/EmptyState.vue'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { boardStatusClass } from '../boardStatus.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import { isStalled, STALL_DAYS } from '../utils/health.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'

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

/** 筛选项各自一个 computed：模板的 v-model:value 要的是可写的单值。 */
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
const stageFilter = computed({
  get: () => route.query.stage || null,
  set: (v) => setQuery({ stage: v || undefined }),
})
const pmFilter = computed({
  get: () => route.query.pm || null,
  set: (v) => setQuery({ pm: v || undefined }),
})
const riskFilter = computed({
  get: () => route.query.risk || 'all',
  set: (v) => setQuery({ risk: v && v !== 'all' ? v : undefined }),
})
/** 在办项目快捷筛选（KPI 卡「在办项目」点击入口）。 */
const activeOnly = computed({
  get: () => route.query.active === '1',
  set: (v) => setQuery({ active: v ? '1' : undefined }),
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
/** 我当前负责的项目数（后端每行带 i_take_it）。 */
const myProjectCount = computed(
  () => allRows.value.filter((r) => r.i_take_it).length
)

/**
 * 排序状态只读：排序由表格的 @sort-change 直接写 URL（一次 replace 改两个 query），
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
const submitting = ref(false)
const formError = ref('')
const form = reactive({ name: '', description: '', pm_id: null, space_id: null })
const mySpaceList = ref([])
const mySpaceOptions = computed(() =>
  mySpaceList.value.map((s) => ({ label: s.name, value: s.id }))
)

const isLead = computed(() => me.value && me.value.role === 'lead')
/** 只有 PM / lead 能建项目（后端会再校验一次；这里只是不给按钮） */
const canCreate = computed(
  () => me.value && (me.value.role === 'pm' || me.value.role === 'lead')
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
/** 建项目时的负责人下拉：任何启用成员都可以当负责人（不限 pm 角色）。 */
const pmSelectOptions = computed(() =>
  pmList.value.map((u) => ({ label: u.name, value: u.id }))
)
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
    if (stageFilter.value && r.stage !== stageFilter.value) return false
    if (pmFilter.value && r.pm_id !== pmFilter.value) return false
    if (activeOnly.value && ['验收通过', '已验收'].includes(r.stage)) return false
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
        stageFilter.value ||
        pmFilter.value ||
        riskFilter.value !== 'all' ||
        activeOnly.value ||
        mineOnly.value
    )
)

/** 顶部 KPI 卡当前是否处于选中态（与下拉/URL 同一套叠加条件）。 */
function isKpiActive(kind) {
  if (kind === 'all') return !hasActiveFilters.value
  if (kind === 'risk') return riskFilter.value === 'any'
  if (kind === 'active') return activeOnly.value
  if (kind === 'accepting') return stageFilter.value === '验收中'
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
    return
  }
  if (kind === 'active') {
    setQuery({ active: activeOnly.value ? undefined : '1' })
    return
  }
  if (kind === 'accepting') {
    setQuery({ stage: stageFilter.value === '验收中' ? undefined : '验收中' })
  }
}

function clearFilters() {
  setQuery({
    q: undefined,
    space: undefined,
    stage: undefined,
    pm: undefined,
    risk: undefined,
    active: undefined,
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
  if (stageFilter.value) {
    chips.push({
      key: 'stage',
      label: `阶段：${stageFilter.value}`,
      remove: () => setQuery({ stage: undefined }),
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
  if (activeOnly.value) {
    chips.push({
      key: 'active',
      label: '只看在办项目',
      remove: () => setQuery({ active: undefined }),
    })
  }
  return chips
})

const createHasContent = computed(
  () => Boolean(form.name.trim() || form.description.trim() || form.pm_id || form.space_id)
)

const summary = computed(() => {
  const list = allRows.value
  return {
    risk: list.filter(
      (r) =>
        r.open_high_severity > 0 ||
        r.overdue_milestones > 0 ||
        isStalled(r.stay_days)
    ).length,
    active: list.filter((r) => !['验收通过', '已验收'].includes(r.stage)).length,
    accepting: list.filter((r) => r.stage === '验收中').length,
  }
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

/** 排序按钮的无障碍名称：包含当前方向，键盘/读屏用户能知道点了会发生什么 */
function sortAriaLabel(label, field) {
  if (sortBy.value !== field) return `${label}，点击排序`
  const dir = sortOrder.value === 'asc' ? '升序' : '降序'
  return `${label}，当前${dir}，点击切换排序方向`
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
  form.name = ''
  form.description = ''
  form.pm_id = null
  form.space_id = null
  formError.value = ''
  try {
    if (!pmList.value.length) pmList.value = await api.users()
    mySpaceList.value = await api.mySpaces()
  } catch (e) {
    notify.error(e)
  }
  createModal.value = true
}

function validateCreate() {
  if (!form.name.trim()) {
    formError.value = '项目名不能为空'
    return false
  }
  if (form.name.trim().length > 200) {
    formError.value = `项目名过长（${form.name.trim().length} 字，上限 200）`
    return false
  }
  formError.value = ''
  return true
}

async function submitCreate() {
  if (submitting.value) return
  if (!validateCreate()) return
  submitting.value = true
  try {
    await api.createProject({
      name: form.name.trim(),
      description: form.description || null,
      pm_id: form.pm_id || null,
      space_id: form.space_id || null,
    })
    createModal.value = false
    notify.success('项目已创建')
    reload()
  } catch (e) {
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

async function requestCloseCreate() {
  if (createHasContent.value) {
    const ok = await confirm({
      title: '放弃填写的内容？',
      content: '项目还没有创建，关闭后已填内容不会保留。',
      positiveText: '关闭',
      negativeText: '继续填写',
    })
    if (!ok) return
  }
  createModal.value = false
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
/* 筛选栏走全局 .filter-card（标签与控件同一行的扁平工具条） */
.filters .field-label {
  display: inline;
}
.filter-item {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.filter-item .n-input,
.filter-item .n-select {
  max-width: 100%;
}
.filter-name-input {
  width: 12rem;
}
.filter-pm-select {
  width: 10.5rem;
}
.filter-space-select {
  width: 12rem;
}
@media (max-width: 768px) {
  .filter-item {
    width: 100%;
    flex-wrap: wrap;
  }
  .filter-name-input,
  .filter-pm-select,
  .filter-space-select {
    flex: 1 1 12rem;
    width: auto;
  }
}
.filters-hint {
  margin-left: auto;
  align-self: center;
}
.filters-hint .note {
  margin: 0;
}

/* KPI 卡：可点击即筛（按钮语义 + 选中态 + 键盘焦点） */
.kpi--button {
  appearance: none;
  text-align: left;
  font: inherit;
  color: inherit;
  cursor: pointer;
  transition: border-color var(--pm-dur) var(--pm-ease),
    background-color var(--pm-dur) var(--pm-ease),
    box-shadow var(--pm-dur) var(--pm-ease);
}
.kpi--button:hover {
  border-color: var(--pm-line-strong);
  box-shadow: var(--pm-shadow-card-hover);
}
.kpi--button:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.kpi--button.kpi--risk-alert {
  border-color: var(--pm-tag-error-border);
  /* 用中性浅底而不是错误色浅底：错误色 rgba 底上的 ghost 文案只有 4.2:1，
     overlay 检测器会报 low-contrast；风险数字与红色描边已足够表达警示。 */
  background: var(--pm-surface);
}
.kpi--button.kpi--selected {
  border-color: var(--pm-accent);
  background: var(--pm-accent-subtle);
}

/* 活跃筛选条件 chips：一眼看清当前筛选，可逐个移除或一键清除 */
.active-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-12);
}
.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 24px;
  padding: 0 4px 0 8px;
  border: 1px solid var(--pm-line);
  border-radius: 999px;
  background: var(--pm-ground);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.filter-chip-x {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--pm-ink-ghost);
  cursor: pointer;
}
.filter-chip-x:hover {
  background: var(--pm-layer);
  color: var(--pm-ink);
}
.filter-chip-x:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 1px;
}

/* 表头排序按钮：整格可点、键盘可达；图标表示当前方向 */
.sort-head {
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
  gap: 4px;
  width: 100%;
  min-height: 24px;
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-soft);
  cursor: pointer;
  text-align: left;
  white-space: nowrap;
}
.sort-head--right {
  justify-content: flex-end;
}
.sort-head:hover,
.sort-head--active {
  color: var(--pm-ink);
}
.sort-head:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 3px;
}
.sort-icon {
  flex: none;
  color: currentColor;
}
/* 表头单元格整格可点（vxe sort-config trigger=cell） */
.table-panel :deep(.sort-th) {
  cursor: pointer;
}

.stay-stalled {
  min-width: 0;
  padding: 0 8px;
  white-space: nowrap;
}
.table-panel :deep(.vxe-body--row) {
  cursor: pointer;
}
.note--inline { margin: 0; }
</style>
