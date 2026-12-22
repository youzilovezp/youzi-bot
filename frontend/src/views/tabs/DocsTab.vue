<template>
  <!-- 需求文档 Tab：索引入口 + 验收时的版本快照口径 -->
  <div>
    <div class="doc-head">
      <h3 class="pm-section-title">需求文档</h3>
      <span class="note note--inline">验收时会记录当前依据的需求版本</span>
    </div>

    <!-- 两种登记方式：传文件 / 贴链接。切模式不清已填的标题与版本 -->
    <div class="inline-form filter-card doc-form">
      <div class="doc-mode segmented" role="group" aria-label="登记方式">
        <button
          type="button"
          class="seg-btn"
          :class="{ 'seg-btn--active': mode === 'link' }"
          :aria-pressed="mode === 'link'"
          @click="mode = 'link'"
        >
          贴链接
        </button>
        <button
          type="button"
          class="seg-btn"
          :class="{ 'seg-btn--active': mode === 'upload' }"
          :aria-pressed="mode === 'upload'"
          @click="mode = 'upload'"
        >
          上传文件
        </button>
      </div>

      <div>
        <label class="field-label field-label--required" for="doc-title">文档标题</label>
        <n-input :input-props="{ id: 'doc-title' }" v-model:value="form.title" placeholder="需求文档标题" class="doc-input-title" />
      </div>

      <div v-if="mode === 'link'">
        <label class="field-label field-label--required" for="doc-url">文档链接</label>
        <n-input :input-props="{ id: 'doc-url' }" v-model:value="form.url" placeholder="https://…" class="doc-input-url" />
      </div>
      <div v-else>
        <label class="field-label field-label--required" for="doc-file">文件</label>
        <div class="doc-file-row">
          <input
            id="doc-file"
            ref="fileInput"
            type="file"
            class="doc-file-input"
            aria-label="选择需求文档文件"
            @change="onPickFile"
          />
          <n-button size="small" tag="label" for="doc-file" class="doc-file-btn">选择文件</n-button>
          <span class="doc-file-name" :class="{ note: !pickedName }">{{ pickedName || '未选择文件' }}</span>
        </div>
      </div>

      <div>
        <label class="field-label" for="doc-version">版本</label>
        <n-input :input-props="{ id: 'doc-version' }" v-model:value="form.version" placeholder="如 v1.2" class="doc-input-version" />
      </div>
      <n-button
        class="doc-submit-btn"
        type="primary"
        :loading="submitting"
        :disabled="submitting"
        @click="submit"
      >
        {{ mode === 'upload' ? '上传登记' : '登记文档' }}
      </n-button>
      <p v-if="formError" class="field-error doc-form-error" role="alert">{{ formError }}</p>
    </div>

    <div v-if="loadError" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <span v-if="docs.length" class="note note--inline">（显示的是上一次的数据）</span>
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
          <a v-if="row.file_name" class="doc-link" :href="row.url" :download="row.file_name">
            下载文件<span class="sr-only">（{{ row.file_name }}）</span>
          </a>
          <a v-else class="doc-link" :href="row.url" target="_blank" rel="noopener">
            打开原文<span class="sr-only">（新窗口）</span>
          </a>
        </template>
      </vxe-column>
      <vxe-column title="操作" width="120">
        <template #default="{ row }">
          <div class="action-cell">
            <n-button size="small" @click="openVersions(row)">版本历史</n-button>
          </div>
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
const formError = ref('')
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
  formError.value = ''
  if (!form.title.trim()) {
    formError.value = '文档标题不能为空'
    return
  }
  if (mode.value === 'link' ? !form.url.trim() : !pickedFile.value) {
    formError.value = mode.value === 'link' ? '文档链接不能为空' : '请先选择一个要上传的文件'
    return
  }
  if (mode.value === 'link' && !/^https?:\/\//i.test(form.url.trim())) {
    formError.value = '文档链接要以 http:// 或 https:// 开头'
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
    formError.value = ''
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
.doc-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
}
.doc-form {
  align-items: flex-end;
  flex-wrap: wrap;
  padding: var(--pm-gap-12);
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
}
.doc-mode { height: var(--pm-control-h); }
.doc-input-title { width: 13rem; max-width: 100%; }
.doc-input-url { width: 17rem; max-width: 100%; }
.doc-input-version { width: 8rem; }
.doc-file-row { display: flex; align-items: center; gap: var(--pm-gap-8); min-height: var(--pm-control-h); }
.doc-file-input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
  overflow: hidden;
}
.doc-file-input:focus-visible + .doc-file-btn {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.doc-file-name { font-size: var(--pm-text-caption); color: var(--pm-ink-soft); }
.doc-form-error { flex-basis: 100%; margin: 0; }
.doc-link { color: var(--pm-accent); text-decoration: none; }
.doc-link:hover { text-decoration: underline; }
.note--inline { margin: 0; }
@media (max-width: 640px) {
  .doc-form > div { flex: 1 1 100%; }
  .doc-input-title, .doc-input-url, .doc-input-version { width: 100%; }
}
</style>
