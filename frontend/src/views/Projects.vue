<template>
  <div>
    <h2 id="page-title">项目台账</h2>
    <div class="note">
      健康度信号做成列（未关 P0/P1、逾期里程碑、停留天数），点表头可按风险排序。
      点行进入项目详情。
    </div>

    <!-- 筛选条：阶段 / PM / 只看有风险（08 §3.1 约定的列筛选；不再是一张干表） -->
    <div class="filters">
      <span class="field-label">阶段</span>
      <n-select
        aria-label="按阶段筛选"
        v-model:value="filters.stage"
        :options="stageOptions"
        clearable
        placeholder="全部"
        style="width: 150px"
      />
      <span class="field-label">PM</span>
      <n-select
        aria-label="按 PM 筛选"
        v-model:value="filters.pm"
        :options="pmOptions"
        clearable
        placeholder="全部"
        style="width: 150px"
      />
      <span class="field-label">只看有风险</span>
      <n-select
        aria-label="风险筛选"
        v-model:value="filters.risk"
        :options="riskOptions"
        placeholder="不限"
        style="width: 170px"
      />
      <n-button :loading="loading" @click="reload">刷新</n-button>
      <n-button v-if="canCreate" type="primary" @click="openCreate">建项目</n-button>
    </div>

    <div v-if="error" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="note" style="margin: 0">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <n-spin :show="loading">
      <vxe-table
        ref="projectsTable"
        border
        show-overflow="title"
        :data="rows"
        :height="460"
        :empty-text="emptyText"
        :sort-config="{ defaultSort: defaultSort }"
        @cell-click="onCellClick"
        @sort-change="onSortChange"
      >
        <vxe-column field="name" title="项目名" min-width="200" />
        <vxe-column field="pm_name" title="PM" width="110" />
        <vxe-column field="stage" title="当前阶段" width="110" />
        <vxe-column
          field="open_high_severity"
          title="未关 P0/P1"
          width="130"
          sortable
          align="right"
          :formatter="numCell"
        />
        <vxe-column
          field="overdue_milestones"
          title="逾期里程碑"
          width="120"
          sortable
          align="right"
          :formatter="numCell"
        />
        <vxe-column
          field="stay_days"
          title="停留天数"
          width="110"
          sortable
          align="right"
          :formatter="daysCell"
        />
        <vxe-column
          field="last_activity_at"
          title="最近更新"
          min-width="170"
          sortable
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column title="操作" width="110">
          <template #default="{ row }">
            <div class="action-cell">
              <n-button size="small" @click.stop="openDetail(row)">详情</n-button>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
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

const route = useRoute()
const router = useRouter()

/** 筛选与排序写 URL query：返回列表时筛选条件还在 */
const filters = reactive({
  stage: route.query.stage || null,
  pm: route.query.pm || null,
  risk: route.query.risk || 'all',
})
const sortBy = ref(route.query.sort || '')
const sortOrder = ref(route.query.order || null)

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
  { label: '任一风险', value: 'any' },
]

const allRows = computed(() => data.value || [])

const rows = computed(() =>
  allRows.value.filter((r) => {
    if (filters.stage && r.stage !== filters.stage) return false
    if (filters.pm && r.pm_id !== filters.pm) return false
    if (filters.risk === 'high' && !(r.open_high_severity > 0)) return false
    if (filters.risk === 'overdue' && !(r.overdue_milestones > 0)) return false
    if (
      filters.risk === 'any' &&
      !(r.open_high_severity > 0 || r.overdue_milestones > 0)
    )
      return false
    return true
  })
)

// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: projectsTable } = useTableScroll(rows, 'projects')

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

function numCell({ cellValue }) {
  return cellValue == null ? '—' : String(cellValue)
}
function daysCell({ cellValue }) {
  return cellValue == null ? '—' : `${cellValue} 天`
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

/** 排序状态也写进 URL（刷新后保持同一排序视图） */
function onSortChange({ field, order }) {
  sortBy.value = order ? field : ''
  sortOrder.value = order || null
  router.replace({
    query: {
      ...route.query,
      sort: order ? field : undefined,
      order: order || undefined,
    },
  })
}

// 筛选写回 URL：返回 / 刷新都能复现同一个视图
watch(
  () => ({ ...filters }),
  (f) => {
    router.replace({
      query: {
        ...route.query,
        stage: f.stage || undefined,
        pm: f.pm || undefined,
        risk: f.risk && f.risk !== 'all' ? f.risk : undefined,
      },
    })
  }
)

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
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 12px;
}
.filters .field-label {
  margin: 0;
}
</style>
