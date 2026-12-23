<template>
  <!-- 需求 Tab：项目 1:N 需求；需求与它的需求文档一对一（1:1）。
       需求文档是需求自带的字段：在这里直接填链接或上传文件、看版本历史，
       不再单独维护一个「需求文档」池去下拉关联。
       需求下挂任务卡片（看板卡片）和缺陷。 -->
  <div>
    <div class="req-head">
      <div>
        <h3 class="pm-section-title">需求</h3>
        <p class="note req-sub">每条需求自带它唯一的需求文档（可贴链接或传文件）；需求下挂任务卡片和缺陷。</p>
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
        empty-text="还没有需求。点右上角「新建需求」建第一条，可同时填它的需求文档。"
      >
        <vxe-column field="title" title="需求" min-width="180" />
        <vxe-column field="doc_title" title="需求文档（一对一）" min-width="230">
          <template #default="{ row }">
            <div v-if="row.doc_id" class="req-doc-cell">
              <a
                class="req-doc-link"
                :href="docHref(row)"
                target="_blank"
                rel="noopener"
                @click.stop
              >
                {{ row.doc_file_name || '打开原文' }}
              </a>
              <span v-if="row.doc_version" class="req-doc-ver">{{ row.doc_version }}</span>
            </div>
            <span v-else class="req-none">未填写</span>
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
        <vxe-column title="操作" width="248">
          <template #default="{ row }">
            <div class="action-cell">
              <n-button size="small" @click="goTasks(row)">看任务</n-button>
              <n-button v-if="row.doc_id" size="small" @click="openVersions(row)">版本</n-button>
              <n-button size="small" @click="openEdit(row)">编辑</n-button>
              <n-button size="small" quaternary type="error" @click="confirmDelete(row)">删除</n-button>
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

    <DocVersionsModal
      v-model:show="versionsOpen"
      :project-id="projectId"
      :doc="versionsDoc"
      @changed="load"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api/index.js'
import RequirementModal from '../../components/RequirementModal.vue'
import DocVersionsModal from '../../components/DocVersionsModal.vue'
import { confirm, errorText, notify } from '../../feedback.js'
import { tableHeightFor } from '../../utils/tableHeight.js'

const props = defineProps({ projectId: { type: String, required: true } })
const router = useRouter()
const rows = ref([])
const error = ref(null)
const loading = ref(false)
const modalOpen = ref(false)
const editing = ref(null)
const versionsOpen = ref(false)
const versionsDoc = ref(null)

const tableHeight = computed(() =>
  rows.value.length ? tableHeightFor(rows.value, { row: 40, header: 40, min: 120 }) : 200
)

function docHref(row) {
  if (!row.doc_url) return '#'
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

function openVersions(row) {
  versionsDoc.value = {
    id: row.doc_id,
    title: row.doc_file_name || row.title,
    url: row.doc_url,
  }
  versionsOpen.value = true
}

async function confirmDelete(row) {
  const ok = await confirm({
    title: `删除需求「${row.title}」？`,
    content: `它的专属需求文档会一起删除。旗下 ${row.task_count} 张任务卡片会保留（只是不再挂在这条需求下）${row.defect_count ? `；注意当前还有 ${row.defect_count} 条缺陷，有缺陷时系统会拦截删除并提示先处理` : ''}。`,
    positiveText: '删除需求',
    negativeText: '取消',
  })
  if (!ok) return
  try {
    await api.deleteRequirement(row.id)
    notify.success('需求已删除')
    load()
  } catch (e) {
    notify.error(e)
  }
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
.req-doc-cell {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.req-doc-link {
  color: var(--pm-accent);
  text-decoration: none;
}
.req-doc-link:hover {
  text-decoration: underline;
}
.req-doc-ver {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.req-none {
  color: var(--pm-ink-ghost);
}
</style>
