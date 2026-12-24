<template>
  <!-- 缺陷管理：层级是 空间 → 项目 → 需求 → 缺陷。
       每条缺陷挂在一条需求（需求文档）下；项目与空间从需求反查。
       只保留核心字段：标题 / 详情 / 严重度 / 状态 / 负责人 / 创建时间。 -->
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">缺陷</h2>
        <p class="pm-page-sub">
          每条缺陷挂在一条需求下，需求属于项目，项目属于空间；按层级筛选和跟进。
        </p>
      </div>
      <div class="pm-page-actions">
        <n-button :loading="loading" @click="reload">刷新</n-button>
        <n-button type="primary" @click="openCreate">登记缺陷</n-button>
      </div>
    </header>

    <div class="filters pm-toolbar filter-card" role="search" aria-label="缺陷筛选">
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
      <div class="filter-item">
        <span class="field-label">项目</span>
        <n-select
          aria-label="按项目筛选"
          v-model:value="projectFilter"
          :options="projectOptions"
          clearable
          filterable
          placeholder="全部项目"
          class="defect-filter-project"
        />
      </div>
      <div class="filter-item">
        <span class="field-label">需求</span>
        <n-select
          aria-label="按需求筛选"
          v-model:value="requirementFilter"
          :options="requirementOptions"
          :loading="filterDocsLoading"
          :disabled="!projectFilter && !requirementFilter"
          clearable
          filterable
          placeholder="全部需求"
          class="defect-filter-requirement"
        />
      </div>
      <div class="filter-item">
        <span class="field-label">状态</span>
        <n-select
          aria-label="按状态筛选"
          v-model:value="statusFilter"
          :options="statusOptions"
          clearable
          placeholder="全部状态"
          class="defect-filter-status"
        />
      </div>
      <div class="filters-hint">
        <span class="note">共 {{ rows.length }} 条缺陷</span>
        <n-button
          v-if="hasFilter"
          size="small"
          quaternary
          @click="clearFilters"
        >
          清除筛选
        </n-button>
      </div>
    </div>

    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="defectsList.stale.value" class="note note--inline">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <n-spin :show="loading" :delay="SPIN_DELAY_MS">
      <div class="table-panel">
        <vxe-table
          ref="defectsTable"
          class="defects-table"
          show-overflow="title"
          :data="rows"
          :height="tableHeight"
        >
          <template #empty>
            <EmptyState
              :title="emptyTitle"
              :description="emptyDesc"
              :action-label="loading || hasFilter ? '' : '登记缺陷'"
              @action="openCreate"
            />
          </template>
          <vxe-column field="title" title="缺陷" min-width="190">
            <template #default="{ row }">
              <span class="defect-title-text">{{ row.title }}</span>
            </template>
          </vxe-column>
          <vxe-column field="space_name" title="空间" width="110">
            <template #default="{ row }">{{ row.space_name || '—' }}</template>
          </vxe-column>
          <vxe-column field="project_name" title="项目" min-width="140">
            <template #default="{ row }">
              <router-link
                v-if="row.project_id"
                class="defect-link"
                :to="`/projects/${row.project_id}`"
              >
                {{ row.project_name || row.project_id }}
              </router-link>
              <span v-else>—</span>
            </template>
          </vxe-column>
          <vxe-column field="requirement_title" title="需求" min-width="160">
            <template #default="{ row }">
              <router-link
                v-if="row.requirement_id"
                class="defect-link"
                :to="{ path: `/projects/${row.project_id}`, query: { tab: 'requirements' } }"
                :title="row.requirement_title || '查看所属需求'"
              >
                {{ row.requirement_title || '需求' }}
              </router-link>
              <span v-else>—</span>
            </template>
          </vxe-column>
          <vxe-column field="doc_title" title="需求文档" min-width="150">
            <template #default="{ row }">
              <a
                v-if="row.doc_title"
                class="defect-link"
                :href="row.doc_url || '#'"
                :target="row.doc_url && !row.doc_url.startsWith('/') ? '_blank' : undefined"
                rel="noopener"
                @click.stop
              >
                {{ row.doc_title }}
              </a>
              <span v-else class="note">未关联</span>
            </template>
          </vxe-column>
          <vxe-column field="severity" title="严重度" width="84">
            <template #default="{ row }">
              <span
                class="prio-badge"
                :class="`pm-prio--${row.severity}`"
                :title="severityHint(row.severity)"
              >
                {{ row.severity }}
              </span>
            </template>
          </vxe-column>
          <vxe-column field="status" title="状态" width="104">
            <template #default="{ row }">
              <span class="pm-status-pill" :class="`pm-status-pill--${row.status}`">
                {{ row.status }}
              </span>
            </template>
          </vxe-column>
          <vxe-column field="assignee_name" title="负责人" width="100">
            <template #default="{ row }">{{ row.assignee_name || '未指派' }}</template>
          </vxe-column>
          <vxe-column field="created_at" title="创建时间" width="150">
            <template #default="{ row }">
              <span class="tabular-nums">{{ formatDateTime(row.created_at) }}</span>
            </template>
          </vxe-column>
          <vxe-column title="操作" width="84">
            <template #default="{ row }">
              <div class="action-cell">
                <n-button size="small" @click="openEdit(row)">编辑</n-button>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
      </div>
    </n-spin>

    <DefectModal
      v-model:show="modalOpen"
      :defect="editing"
      :projects="projects"
      :users="users"
      :default-project-id="projectFilter || ''"
      :default-requirement-id="requirementFilter || ''"
      @saved="onSaved"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import DefectModal from '../components/DefectModal.vue'
import EmptyState from '../components/EmptyState.vue'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { errorText, notify } from '../feedback.js'
import { severityHint } from '../terms.js'
import { formatDateTime } from '../utils/format.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'
import { tableHeightFor } from '../utils/tableHeight.js'

const route = useRoute()
const router = useRouter()

/** 筛选写 URL query（可分享、可后退）；空值不留在地址栏 */
function setQuery(patch) {
  const query = { ...route.query, ...patch }
  for (const key of Object.keys(query)) {
    if (query[key] === undefined || query[key] === null || query[key] === '') {
      delete query[key]
    }
  }
  router.replace({ query })
}

const spaceFilter = computed({
  get: () => route.query.space || null,
  set: (v) => setQuery({ space: v || undefined, project: undefined, requirement: undefined }),
})
const projectFilter = computed({
  get: () => route.query.project || null,
  set: (v) => setQuery({ project: v || undefined, requirement: undefined }),
})
const requirementFilter = computed({
  get: () => route.query.requirement || null,
  set: (v) => setQuery({ requirement: v || undefined }),
})
const statusFilter = computed({
  get: () => route.query.status || null,
  set: (v) => setQuery({ status: v || undefined }),
})

const statusOptions = [
  { label: '待处理', value: '待处理' },
  { label: '处理中', value: '处理中' },
  { label: '已关闭', value: '已关闭' },
]

const projectsList = useAsyncList((signal) => api.projects({ signal }))
const usersList = useAsyncList(() => api.users())
const defectsList = useAsyncList((signal) =>
  api.defects(
    {
      space_id: route.query.space,
      project_id: route.query.project,
      requirement_id: route.query.requirement,
      status: route.query.status,
    },
    { signal }
  )
)

const projects = computed(() => projectsList.data.value || [])
const users = computed(() => usersList.data.value || [])
const rows = computed(() => defectsList.data.value || [])
const loading = computed(
  () => defectsList.loading.value || projectsList.loading.value || usersList.loading.value
)
const error = computed(
  () => defectsList.error.value || projectsList.error.value || null
)

const spaceOptions = computed(() => {
  const seen = new Map()
  for (const p of projects.value) {
    if (p.space_id) seen.set(p.space_id, p.space_name || p.space_id)
  }
  return [...seen].map(([value, label]) => ({ label, value }))
})
const projectOptions = computed(() => {
  const list = spaceFilter.value
    ? projects.value.filter((p) => p.space_id === spaceFilter.value)
    : projects.value
  return list.map((p) => ({
    label: p.space_name ? `${p.name}（${p.space_name}）` : p.name,
    value: p.id,
  }))
})

/** 需求选项：只有选了项目才加载（需求是项目下的，不跨项目混选） */
const filterDocs = ref([])
const filterDocsLoading = ref(false)
async function loadFilterDocs(pid) {
  filterDocs.value = []
  if (!pid) return
  filterDocsLoading.value = true
  try {
    filterDocs.value = (await api.projectRequirements(pid)) || []
  } catch {
    filterDocs.value = []
  } finally {
    filterDocsLoading.value = false
  }
}
watch(projectFilter, (pid) => loadFilterDocs(pid))

/** 需求选项：只有选了项目才加载（需求是项目下的，不跨项目混选） */
const requirementOptions = computed(() => {
  // 从卡片上的「缺陷 N」跳过来时，URL 里只有 requirement（没带 project）：
  // 那时需求下拉是空的，但已经选中的那条需求要显示出来（不然筛选框一片空白，
  // 用户以为没筛上）。从接口回来的缺陷行里能拿到需求标题，用它补上。
  const opts = filterDocs.value.map((d) => ({
    label: d.version ? `${d.title}（${d.version}）` : d.title,
    value: d.id,
  }))
  const rid = requirementFilter.value
  if (rid && !opts.some((o) => o.value === rid)) {
    const fromRow = rows.value.find((r) => r.requirement_id === rid)
    const title = fromRow?.requirement_title
    opts.unshift({ label: title || '当前需求', value: rid })
  }
  return opts
})

watch(
  () => [route.query.space, route.query.project, route.query.requirement, route.query.status],
  () => defectsList.run()
)

const hasFilter = computed(
  () => Boolean(spaceFilter.value || projectFilter.value || requirementFilter.value || statusFilter.value)
)

function clearFilters() {
  setQuery({ space: undefined, project: undefined, requirement: undefined, status: undefined })
}

const emptyTitle = computed(() => {
  if (defectsList.loading.value) return '正在加载缺陷…'
  if (defectsList.error.value) return '加载失败'
  if (hasFilter.value) return '当前筛选下没有缺陷'
  return '还没有缺陷'
})
const emptyDesc = computed(() => {
  if (defectsList.loading.value) return ''
  if (defectsList.error.value) return '请点上方「重试」重新加载。'
  if (hasFilter.value) return '调整或清除筛选条件，查看全部缺陷。'
  return '点右上角「登记缺陷」，选好项目和需求就能建。'
})

const { tableRef: defectsTable } = useTableScroll(rows, 'defects')
const tableHeight = computed(() =>
  rows.value.length ? tableHeightFor(rows.value, { row: 40, header: 40, min: 120 }) : 220
)

const modalOpen = ref(false)
const editing = ref(null)

function openCreate() {
  editing.value = null
  modalOpen.value = true
}

function openEdit(row) {
  editing.value = row
  modalOpen.value = true
}

async function onSaved() {
  notify.success(editing.value ? '已保存' : '已登记缺陷')
  editing.value = null
  await defectsList.run()
}

function reload() {
  return Promise.all([
    defectsList.run(),
    projectsList.run(),
    usersList.run(),
    loadFilterDocs(projectFilter.value),
  ])
}

onMounted(() => {
  reload()
})
</script>

<style scoped>
.defects-table {
  width: 100%;
}
.defect-title-text {
  font-weight: 500;
  color: var(--pm-ink);
}
.defect-link {
  color: var(--pm-accent);
  text-decoration: none;
}
.defect-link:hover {
  text-decoration: underline;
}
.defect-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: var(--pm-radius);
}
.defect-filter-project,
.defect-filter-requirement {
  width: 13rem;
  max-width: 100%;
}
.filter-space-select {
  width: 11rem;
  max-width: 100%;
}
.defect-filter-status {
  width: 8.5rem;
  max-width: 100%;
}
.filters .field-label {
  display: inline;
  white-space: nowrap;
}
.filter-item {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.filter-item .n-select {
  max-width: 100%;
}
.filters-hint {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  margin-left: auto;
  align-self: center;
}
.filters-hint .note {
  margin: 0;
}
@media (max-width: 768px) {
  .filter-item {
    width: 100%;
    flex-wrap: wrap;
  }
  .filter-item .n-select {
    flex: 1 1 12rem;
    width: auto;
  }
}
</style>
