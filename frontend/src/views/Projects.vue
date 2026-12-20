<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">项目台账</h2>
        <!-- 阈值基准写在界面上（不是只写在文档里）：没有它，「停留天数」只是个数字，
             用户判断不了自己的项目算不算卡住（A6-1）。 -->
        <p class="pm-page-sub">
          停留超过 {{ STALL_DAYS }} 天算「停滞」；「任一风险」= 未关 P0/P1、逾期里程碑、停滞三者之一。
        </p>
      </div>
      <div class="pm-page-actions">
        <n-button :loading="loading" @click="reload">刷新</n-button>
        <n-button v-if="canCreate" type="primary" @click="openCreate">建项目</n-button>
      </div>
    </header>

    <!-- 项目台账摘要：把「几件事、几件有风险」放到最上面，不用逐行数 -->
    <div class="kpi-strip" aria-label="项目台账摘要">
      <div class="kpi">
        <span class="kpi-label">全部项目</span>
        <span class="kpi-value">{{ allRows.length }}</span>
        <span class="kpi-sub">台账里的全部项目</span>
      </div>
      <div class="kpi kpi--tint">
        <span class="kpi-label">有风险</span>
        <span class="kpi-value" :class="{ 'kpi-value--danger': summary.risk > 0 }">
          {{ summary.risk }}
        </span>
        <span class="kpi-sub">未关 P0/P1 · 逾期里程碑 · 停滞</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">在办项目</span>
        <span class="kpi-value kpi-value--accent">{{ summary.active }}</span>
        <span class="kpi-sub">未到「验收通过 / 已验收」</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">验收中</span>
        <span class="kpi-value">{{ summary.accepting }}</span>
        <span class="kpi-sub">正在等验收结论</span>
      </div>
    </div>

    <!-- 筛选条：阶段 / PM / 只看有风险（08 §3.1 约定的列筛选；不再是一张干表） -->
    <div class="filters pm-toolbar filter-card">
      <div>
        <span class="field-label">阶段</span>
        <n-select
          aria-label="按阶段筛选"
          v-model:value="stageFilter"
          :options="stageOptions"
          clearable
          placeholder="全部"
          style="width: 150px"
        />
      </div>
      <div>
        <span class="field-label">PM</span>
        <n-select
          aria-label="按 PM 筛选"
          v-model:value="pmFilter"
          :options="pmOptions"
          clearable
          placeholder="全部"
          style="width: 150px"
        />
      </div>
      <div>
        <span class="field-label">只看有风险</span>
        <n-select
          aria-label="风险筛选"
          v-model:value="riskFilter"
          :options="riskOptions"
          placeholder="不限"
          style="width: 190px"
        />
      </div>
      <div class="filters-hint">
        <span class="note">共 {{ rows.length }} 个项目符合当前筛选</span>
      </div>
    </div>

    <div v-if="error" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="note" style="margin: 0">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <n-spin :show="loading" :delay="SPIN_DELAY_MS">
      <div class="table-panel">
      <vxe-table
        ref="projectsTable"
        show-overflow="title"
        :data="rows"
        :height="tableHeight"
        :empty-text="emptyText"
        :sort-config="{ defaultSort: defaultSort }"
        @cell-click="onCellClick"
        @sort-change="onSortChange"
      >
        <vxe-column field="name" title="项目名" min-width="230">
          <template #default="{ row }">
            <span class="cell-person">
              <span class="cell-avatar cell-avatar--accent" aria-hidden="true">
                {{ projectInitial(row.name) }}
              </span>
              <span class="cell-main">{{ row.name }}</span>
            </span>
          </template>
        </vxe-column>
        <vxe-column field="pm_name" title="PM" width="120">
          <template #default="{ row }">
            <span v-if="row.pm_name" class="cell-person">
              <span class="cell-avatar" aria-hidden="true">{{ projectInitial(row.pm_name) }}</span>
              <span class="cell-main">{{ row.pm_name }}</span>
            </span>
            <span v-else class="note">—</span>
          </template>
        </vxe-column>
        <vxe-column field="stage" title="当前阶段" width="126">
          <template #default="{ row }">
            <span class="stage-pill" :class="`stage-pill--${row.stage}`">
              <i class="pm-dot" aria-hidden="true" />
              {{ row.stage || '—' }}
            </span>
          </template>
        </vxe-column>
        <vxe-column
          field="open_high_severity"
          title="未关 P0/P1"
          width="130"
          sortable
          align="right"
        >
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
          width="120"
          sortable
          align="right"
        >
          <template #default="{ row }">
            <span
              class="risk-num"
              :class="{ 'risk-num--warn': row.overdue_milestones > 0 }"
            >
              {{ numCell(row.overdue_milestones) }}
            </span>
          </template>
        </vxe-column>
        <vxe-column field="stay_days" title="停留天数" width="156" sortable align="right">
          <template #default="{ row }">
            <span v-if="isStalled(row.stay_days)" class="risk-num risk-num--warn stay-stalled">
              {{ daysCell(row.stay_days) }} · 停滞
            </span>
            <span v-else class="tabular-nums">{{ daysCell(row.stay_days) }}</span>
          </template>
        </vxe-column>
        <vxe-column field="last_activity_at" title="最近更新" min-width="160" sortable>
          <template #default="{ row }">
            <span class="tabular-nums">{{ formatDateTime(row.last_activity_at) }}</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="96">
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
    >
      <n-card title="建项目" style="width: min(560px, 92vw)">
        <div class="note">PM 建项目时默认自己是负责人；lead 可另选 PM。</div>
        <n-space vertical style="margin-top: 10px">
          <div>
            <label class="field-label" for="new-project-name">项目名</label>
            <n-input
              :input-props="{ id: 'new-project-name' }"
              v-model:value="form.name"
              placeholder="必填，≤200 字"
              maxlength="200"
              @update:value="formError = ''"
            />
            <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>
          </div>
          <div>
            <label class="field-label" for="new-project-desc">项目说明（可选）</label>
            <n-input
              :input-props="{ id: 'new-project-desc' }"
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="一句话说明项目目标"
            />
          </div>
          <div v-if="isLead">
            <span class="field-label">指定 PM（可选）</span>
            <n-select
              aria-label="指定 PM"
              v-model:value="form.pm_id"
              :options="pmSelectOptions"
              placeholder="不选则默认自己"
              clearable
            />
          </div>
        </n-space>
        <n-space style="margin-top: 12px">
          <n-button
            type="primary"
            :loading="submitting"
            :disabled="submitting"
            @click="submitCreate"
          >
            创建
          </n-button>
          <n-button :disabled="submitting" @click="requestCloseCreate">取消</n-button>
        </n-space>
      </n-card>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { isStalled, STALL_DAYS } from '../utils/health.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'
import { tableHeightFor } from '../utils/tableHeight.js'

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

/** 三个筛选项各自一个 computed：模板的 v-model:value 要的是可写的单值。 */
const stageFilter = computed({
  get: () => route.query.stage || null,
  set: (v) => {
    router.replace({ query: { ...route.query, stage: v || undefined } })
  },
})
const pmFilter = computed({
  get: () => route.query.pm || null,
  set: (v) => {
    router.replace({ query: { ...route.query, pm: v || undefined } })
  },
})
const riskFilter = computed({
  get: () => route.query.risk || 'all',
  set: (v) => {
    router.replace({
      query: { ...route.query, risk: v && v !== 'all' ? v : undefined },
    })
  },
})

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
const form = reactive({ name: '', description: '', pm_id: null })

const isLead = computed(() => me.value && me.value.role === 'lead')
/** 只有 PM / lead 能建项目（后端会再校验一次；这里只是不给按钮） */
const canCreate = computed(
  () => me.value && (me.value.role === 'pm' || me.value.role === 'lead')
)

const stageOptions = ['研发中', '验收中', '返工中', '验收通过', '已验收'].map((v) => ({
  label: v,
  value: v,
}))
const pmOptions = computed(() =>
  pmList.value.map((u) => ({ label: u.name, value: u.id }))
)
const pmSelectOptions = pmOptions
const riskOptions = [
  { label: '不限', value: 'all' },
  { label: '有未关 P0/P1', value: 'high' },
  { label: '有逾期里程碑', value: 'overdue' },
  { label: `停滞（停留 > ${STALL_DAYS} 天）`, value: 'stalled' },
  { label: '任一风险', value: 'any' },
]

const allRows = computed(() => data.value || [])

const rows = computed(() =>
  allRows.value.filter((r) => {
    if (stageFilter.value && r.stage !== stageFilter.value) return false
    if (pmFilter.value && r.pm_id !== pmFilter.value) return false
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
)

// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: projectsTable } = useTableScroll(rows, 'projects')
// 表格高度：行少贴合内容，行多封顶 560 内滚
const tableHeight = computed(() => tableHeightFor(rows.value))

const defaultSort = computed(() =>
  sortBy.value ? { field: sortBy.value, order: sortOrder.value } : undefined
)

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  if (error.value) return '加载失败，请点上方「重试」'
  if (allRows.value.length) return '当前筛选条件下没有项目。清掉上方筛选可看全部。'
  return '还没有项目。点「建项目」创建第一个，然后到项目详情里指派研发。'
})

const createHasContent = computed(
  () => Boolean(form.name.trim() || form.description.trim() || form.pm_id)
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
function onSortChange({ field, order }) {
  router.replace({
    query: {
      ...route.query,
      sort: order ? field : undefined,
      order: order || undefined,
    },
  })
}

async function loadMe() {
  try {
    me.value = await api.me()
    if (isLead.value) {
      const pms = await api.users('pm')
      pmList.value = pms
    }
  } catch {
    me.value = null
  }
}

async function openCreate() {
  form.name = ''
  form.description = ''
  form.pm_id = null
  formError.value = ''
  if (isLead.value && !pmList.value.length) {
    try {
      pmList.value = await api.users('pm')
    } catch (e) {
      notify.error(e)
    }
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
      pm_id: isLead.value ? form.pm_id || null : null,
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
})
</script>

<style scoped>
/* 筛选栏走全局 .filter-card（标签与控件同一行的扁平工具条） */
.filters .field-label {
  display: inline;
}
.filters-hint {
  margin-left: auto;
  align-self: center;
}
.filters-hint .note {
  margin: 0;
}
.stay-stalled {
  min-width: 0;
  padding: 0 8px;
  white-space: nowrap;
}
.table-panel :deep(.vxe-body--row) {
  cursor: pointer;
}
</style>
