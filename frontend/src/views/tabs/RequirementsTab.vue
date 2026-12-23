<template>
  <!-- 需求 Tab：项目 1:N 需求；需求可关联一篇需求文档（可选）。
       看板上的卡片（任务）和缺陷都挂在需求下，需求文档由需求自动带出。 -->
  <div>
    <div class="req-head">
      <div>
        <h3 class="pm-section-title">需求</h3>
        <p class="note req-sub">需求下挂任务卡片和缺陷；关联需求文档后，卡片和缺陷会自动带出这份文档。</p>
      </div>
      <n-button type="primary" size="small" @click="openCreate">新建需求</n-button>
    </div>

    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <div class="table-panel">
      <vxe-table
        show-overflow="title"
        :data="rows"
        :height="tableHeight"
        empty-text="还没有需求。点右上角「新建需求」建第一条。"
      >
        <vxe-column field="title" title="需求" min-width="180" />
        <vxe-column field="doc_title" title="关联需求文档" min-width="180">
          <template #default="{ row }">
            <a
              v-if="row.doc_id"
              class="req-doc-link"
              :href="docHref(row)"
              :target="row.doc_url && !row.doc_url.startsWith('/') ? '_blank' : undefined"
              rel="noopener"
              @click.stop
            >
              {{ row.doc_title || '打开文档' }}
            </a>
            <span v-else class="req-none">未关联</span>
          </template>
        </vxe-column>
        <vxe-column field="task_count" title="任务卡片" width="100">
          <template #default="{ row }">
            <span class="tabular-nums">{{ row.task_count }}</span>
          </template>
        </vxe-column>
        <vxe-column field="defect_count" title="缺陷" width="80">
          <template #default="{ row }">
            <span class="tabular-nums">{{ row.defect_count }}</span>
          </template>
        </vxe-column>
        <vxe-column field="status" title="状态" width="100">
          <template #default="{ row }">
            <span class="pm-status-pill" :class="row.status === '已完成' ? 'pm-status-pill--已关闭' : 'pm-status-pill--处理中'">
              {{ row.status }}
            </span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="170">
          <template #default="{ row }">
            <div class="action-cell">
              <n-button size="small" @click="goTasks(row)">看任务</n-button>
              <n-button size="small" @click="openEdit(row)">编辑</n-button>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
    </div>

    <RequirementModal
      v-model:show="modalOpen"
      :project-id="projectId"
      :requirement="editing"
      @saved="onSaved"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api/index.js'
import RequirementModal from '../../components/RequirementModal.vue'
import { errorText, notify } from '../../feedback.js'
import { tableHeightFor } from '../../utils/tableHeight.js'

const props = defineProps({ projectId: { type: String, required: true } })
const router = useRouter()
const rows = ref([])
const error = ref(null)
const loading = ref(false)
const modalOpen = ref(false)
const editing = ref(null)

const tableHeight = computed(() =>
  rows.value.length ? tableHeightFor(rows.value, { row: 40, header: 40, min: 120 }) : 200
)

function docHref(row) {
  if (!row.doc_url) return '#'
  if (row.doc_url.startsWith('/api')) return row.doc_url
  return row.doc_url
}

function goTasks(row) {
  router.push({ path: '/board', query: { project: props.projectId, requirement: row.id } })
}

function openCreate() {
  editing.value = null
  modalOpen.value = true
}

function openEdit(row) {
  editing.value = row
  modalOpen.value = true
}

async function load() {
  loading.value = true
  try {
    rows.value = (await api.projectRequirements(props.projectId)) || []
    error.value = null
  } catch (e) {
    error.value = e
  } finally {
    loading.value = false
  }
}

function onSaved() {
  notify.success(editing.value ? '需求已保存' : '已新建需求')
  editing.value = null
  load()
}

onMounted(load)
</script>

<style scoped>
.req-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--pm-gap-16);
  margin-bottom: var(--pm-gap-12);
}
.req-sub {
  margin: 0;
}
.req-doc-link {
  color: var(--pm-accent);
  text-decoration: none;
}
.req-doc-link:hover {
  text-decoration: underline;
}
.req-none {
  color: var(--pm-ink-ghost);
}
</style>
