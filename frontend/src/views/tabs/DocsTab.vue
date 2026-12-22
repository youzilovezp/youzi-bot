<template>
  <!-- 需求文档 Tab：索引入口 + 验收时的版本快照口径 -->
  <div>
    <h3 class="pm-section-title">需求文档</h3>

    <!-- 两种登记方式：传文件 / 贴链接。切模式不清已填的标题与版本 -->
    <div class="inline-form filter-card doc-form">
      <div class="doc-mode" role="tablist" aria-label="登记方式">
        <button
          type="button"
          role="tab"
          class="doc-mode-btn"
          :aria-selected="mode === 'link'"
          :class="{ 'doc-mode-btn--on': mode === 'link' }"
          @click="mode = 'link'"
        >
          贴链接
        </button>
        <button
          type="button"
          role="tab"
          class="doc-mode-btn"
          :aria-selected="mode === 'upload'"
          :class="{ 'doc-mode-btn--on': mode === 'upload' }"
          @click="mode = 'upload'"
        >
          上传文件
        </button>
      </div>

      <div>
        <label class="field-label" for="doc-title">文档标题</label>
        <n-input :input-props="{ id: 'doc-title' }" v-model:value="form.title" placeholder="需求文档标题" style="width: 200px" />
      </div>

      <div v-if="mode === 'link'">
        <label class="field-label" for="doc-url">文档链接</label>
        <n-input :input-props="{ id: 'doc-url' }" v-model:value="form.url" placeholder="https://…" style="width: 280px" />
      </div>
      <div v-else>
        <label class="field-label" for="doc-file">文件</label>
        <input
          id="doc-file"
          ref="fileInput"
          type="file"
          class="doc-file"
          aria-label="选择需求文档文件"
          @change="onPickFile"
        />
        <span v-if="pickedName" class="note doc-file-name">{{ pickedName }}</span>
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
        {{ mode === 'upload' ? '上传登记' : '登记文档' }}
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
      <vxe-column title="来源" width="90">
        <template #default="{ row }">{{ row.file_name ? '上传' : '链接' }}</template>
      </vxe-column>
      <vxe-column field="owner_name" title="负责人" width="110" />
      <vxe-column
        field="updated_at"
        title="更新时间"
        width="200"
        :formatter="({ cellValue }) => formatDateTime(cellValue)"
      />
      <vxe-column title="打开" width="160">
        <template #default="{ row }">
          <!-- 上传的文档：file_name 非空，浏览器按 Content-Disposition 存成原文件名 -->
          <a v-if="row.file_name" :href="row.url" :download="row.file_name">
            下载文件<span class="sr-only">（{{ row.file_name }}）</span>
          </a>
          <a v-else :href="row.url" target="_blank" rel="noopener">
            打开原文<span class="sr-only">（新窗口）</span>
          </a>
        </template>
      </vxe-column>
      <vxe-column title="操作" width="120">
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
// 登记方式：贴链接 / 上传文件
const mode = ref('link')
const fileInput = ref(null)
const pickedFile = ref(null)
const pickedName = computed(() => pickedFile.value?.name || '')

function onPickFile(e) {
  pickedFile.value = e.target.files?.[0] || null
  // 没填标题就先用文件名（去掉扩展名）当标题，省一次输入
  if (pickedFile.value && !form.title.trim()) {
    form.title = pickedFile.value.name.replace(/\.[^.]+$/, '')
  }
}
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
  if (!form.title.trim()) {
    notify.warning('文档标题要填')
    return
  }
  if (mode.value === 'link' ? !form.url.trim() : !pickedFile.value) {
    notify.warning(mode.value === 'link' ? '文档链接要填' : '先选一个文件')
    return
  }
  submitting.value = true
  try {
    if (mode.value === 'upload') {
      const fd = new FormData()
      fd.append('title', form.title.trim())
      if (form.version) fd.append('version', form.version)
      fd.append('file', pickedFile.value)
      await api.uploadDoc(props.projectId, fd)
      notify.success('文档已上传')
      pickedFile.value = null
      if (fileInput.value) fileInput.value.value = ''
    } else {
      await api.addDoc(props.projectId, {
        title: form.title.trim(),
        url: form.url.trim(),
        version: form.version || null,
      })
      notify.success('文档已登记')
      form.url = ''
    }
    form.title = ''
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

<style scoped>
.doc-form {
  align-items: flex-end;
  flex-wrap: wrap;
}
.doc-mode {
  display: inline-flex;
  border: 1px solid var(--pm-line-strong);
  border-radius: 6px;
  overflow: hidden;
  height: 28px;
}
.doc-mode-btn {
  border: 0;
  background: transparent;
  padding: 0 12px;
  font-size: 12px;
  color: var(--pm-ink-faint);
  cursor: pointer;
}
.doc-mode-btn--on {
  background: var(--pm-accent);
  color: var(--pm-ground);
}
.doc-mode-btn:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: -2px;
}
.doc-file {
  font-size: 12px;
  max-width: 240px;
}
.doc-file-name {
  margin-left: 6px;
}
</style>
