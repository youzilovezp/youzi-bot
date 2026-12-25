<template>
  <!-- 需求文档版本历史：登记新版本 + 版本列表。
       正文在外部系统（飞书文档 / GitHub），这里只存版本号 / 链接 / 变更说明，
       旧版本行不覆盖，方便回溯「这版需求是哪一版」。

       2026-12-25 简化：去掉在线预览（正文快照）与版本 diff —— 日常小团队
       不会把正文贴第二遍，留着只是负担。后端接口仍在，需要时再加回界面。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    preset="card"
    :bordered="false"
    class="docv-modal pm-modal"
    :style="{ width: 'min(720px, 94vw)' }"
    :title="`版本历史 · ${doc?.title || '需求文档'}`"
    @update:show="(v) => emit('update:show', v)"
  >
    <div class="docv-head">
      <a
        v-if="doc?.url"
        :href="doc.url"
        target="_blank"
        rel="noopener"
        class="docv-link"
      >打开原文<span class="sr-only">（新窗口）</span></a>
    </div>

    <!-- 登记新版本 -->
    <div class="docv-form">
      <div class="docv-line">
        <label class="field-label field-label--optional" for="docv-version">新版本号</label>
        <n-input
          :input-props="{ id: 'docv-version' }"
          v-model:value="form.version"
          placeholder="如 v1.2"
          aria-required="true"
          class="docv-version-input"
        />
        <label class="field-label" for="docv-url">链接</label>
        <n-input
          :input-props="{ id: 'docv-url' }"
          v-model:value="form.url"
          placeholder="https://…"
          class="docv-flex-input"
        />
      </div>
      <div class="docv-line">
        <label class="field-label" for="docv-note">变更说明（可选）</label>
        <n-input
          :input-props="{ id: 'docv-note' }"
          v-model:value="form.note"
          placeholder="这版改了什么"
          class="docv-flex-input"
        />
        <n-button
          type="primary"
          size="small"
          :loading="submitting"
          :disabled="submitting"
          @click="submitVersion"
        >
          登记新版本
        </n-button>
      </div>
    </div>

    <div v-if="error" class="field-error" role="alert">{{ error }}</div>

    <div class="table-panel docv-table-panel">
      <vxe-table
        :data="versions"
        show-overflow="title"
        height="240"
        :empty-text="loading ? '加载中…' : '还没有版本记录。'"
      >
        <vxe-column field="version" title="版本" width="110" />
        <vxe-column field="note" title="变更说明" min-width="180" />
        <vxe-column
          field="created_at"
          title="登记时间"
          width="150"
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column field="created_by_name" title="记录人" width="90" />
      </vxe-table>
    </div>
  </n-modal>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  projectId: { type: String, required: true },
  doc: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'changed'])

const versions = ref([])
const loading = ref(false)
const error = ref('')
const submitting = ref(false)
const form = reactive({ version: '', url: '', note: '' })

async function loadVersions() {
  if (!props.doc) return
  loading.value = true
  error.value = ''
  try {
    versions.value = await api.docVersions(props.projectId, props.doc.id)
  } catch (e) {
    error.value = errorText(e)
    notify.error(e)
  } finally {
    loading.value = false
  }
}

async function submitVersion() {
  if (submitting.value) return
  if (!form.version.trim()) {
    notify.warning('版本号不能为空')
    return
  }
  submitting.value = true
  error.value = ''
  try {
    await api.addDocVersion(props.projectId, props.doc.id, {
      version: form.version.trim(),
      url: form.url.trim() || undefined,
      note: form.note.trim() || undefined,
    })
    notify.success('新版本已登记')
    form.version = ''
    form.note = ''
    emit('changed')
    await loadVersions()
  } catch (e) {
    error.value = errorText(e)
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

watch(
  () => [props.show, props.doc?.id],
  ([v]) => {
    if (!v || !props.doc) return
    form.version = ''
    form.url = props.doc.url || ''
    form.note = ''
    error.value = ''
    loadVersions()
  },
  { immediate: true }
)
</script>

<style scoped>
.docv-head {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  margin-bottom: var(--pm-gap-6);
}
.docv-link {
  color: var(--pm-accent);
  font-size: var(--pm-text-sm);
}
.docv-form {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-6);
  margin-bottom: var(--pm-gap-6);
}
.docv-line {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  flex-wrap: wrap;
}
.docv-version-input { width: 7rem; }
.docv-flex-input { flex: 1; min-width: 10rem; }
.docv-table-panel { margin-bottom: var(--pm-gap-8); }
</style>
