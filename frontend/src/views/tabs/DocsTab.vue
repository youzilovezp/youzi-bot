<template>
  <!-- 需求文档 Tab：索引入口 + 验收时的版本快照口径 -->
  <div>
    <h3 class="pm-section-title">需求文档</h3>

    <div class="inline-form filter-card">
      <div>
        <label class="field-label" for="doc-title">文档标题</label>
        <n-input :input-props="{ id: 'doc-title' }" v-model:value="form.title" placeholder="需求文档标题" style="width: 200px" />
      </div>
      <div>
        <label class="field-label" for="doc-url">文档链接</label>
        <n-input :input-props="{ id: 'doc-url' }" v-model:value="form.url" placeholder="https://…" style="width: 280px" />
      </div>
      <div>
        <label class="field-label" for="doc-version">版本</label>
        <n-input :input-props="{ id: 'doc-version' }" v-model:value="form.version" placeholder="如 v1.2" style="width: 130px" />
      </div>
      <n-button
        type="primary"
        :loading="submitting"
        :disabled="submitting"
        @click="submit"
      >
        登记文档
      </n-button>
    </div>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <span v-if="docs.length" class="note" style="margin: 0">（显示的是上一次的数据）</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <div class="table-panel">
    <vxe-table
      ref="docsTable"
      show-overflow="title"
      :data="docs"
      :height="tableHeight"
      :empty-text="emptyText"
    >
      <vxe-column field="title" title="标题" min-width="200" />
      <vxe-column field="version" title="版本" width="100" />
      <vxe-column field="owner_name" title="负责人" width="110" />
      <vxe-column
        field="updated_at"
        title="更新时间"
        width="200"
        :formatter="({ cellValue }) => formatDateTime(cellValue)"
      />
      <vxe-column title="打开" width="130">
        <template #default="{ row }">
          <a :href="row.url" target="_blank" rel="noopener">
            打开原文<span class="sr-only">（新窗口）</span>
          </a>
        </template>
      </vxe-column>
      <vxe-column title="版本" width="120">
        <template #default="{ row }">
          <n-button size="small" @click="openVersions(row)">版本历史</n-button>
        </template>
      </vxe-column>
    </vxe-table>
    </div>

    <!-- 版本历史 / 在线预览（正文快照）/ 版本 diff -->
    <DocVersionsModal
      v-model:show="versionsShow"
      :project-id="props.projectId"
      :doc="versionsDoc"
      @changed="load"
    />
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../../api/index.js'
import DocVersionsModal from '../../components/DocVersionsModal.vue'
import { useTableScroll } from '../../composables/useTableScroll.js'
import { errorText, notify } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'
import { tableHeightFor } from '../../utils/tableHeight.js'

const props = defineProps({ projectId: { type: String, required: true } })

const docs = ref([])
// 表格高度：行少贴合内容，行多封顶 560 内滚
const tableHeight = computed(() => tableHeightFor(docs.value))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: docsTable } = useTableScroll(docs, 'project-docs')
const loadError = ref(null)
const loading = ref(false)
const submitting = ref(false)
const form = reactive({ title: '', url: '', version: '' })
// 版本历史弹窗（在线预览 + 版本 diff）
const versionsShow = ref(false)
const versionsDoc = ref(null)

function openVersions(row) {
  versionsDoc.value = row
  versionsShow.value = true
}

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  return '还没有登记需求文档。填上面的表单登记第一条，验收时的版本快照会引用它。'
})

let seq = 0
async function load() {
  const mine = ++seq
  loading.value = true
  try {
    const res = await api.projectDocs(props.projectId)
    if (mine !== seq) return
    docs.value = res
    loadError.value = null
  } catch (e) {
    if (mine !== seq) return
    loadError.value = e
    notify.error(e)
  } finally {
    if (mine === seq) loading.value = false
  }
}

async function submit() {
  if (submitting.value) return
  if (!form.title.trim() || !form.url.trim()) {
    notify.warning('标题和链接都要填')
    return
  }
  submitting.value = true
  try {
    await api.addDoc(props.projectId, {
      title: form.title.trim(),
      url: form.url.trim(),
      version: form.version || null,
    })
    notify.success('文档已登记')
    form.title = ''
    form.url = ''
    form.version = ''
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.projectId,
  () => {
    docs.value = []
    load()
  },
  { immediate: true }
)
defineExpose({ load })
</script>
