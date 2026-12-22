<template>
  <!-- 需求文档版本历史：登记新版本 + 在线预览（正文快照）+ 版本对比。
       正文在外部系统（飞书文档 / GitHub），这里存的是每版的快照（标题/链接/
       版本号/可选纯文本正文/变更说明）。旧版本快照不覆盖，旧轮次仍可回溯。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    preset="card"
    :bordered="false"
    class="docv-modal pm-modal"
    :style="{ width: 'min(780px, 94vw)' }"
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
      <div>
        <label class="field-label" for="docv-content">正文快照（可选，纯文本）</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'docv-content' }"
          v-model:value="form.content"
          placeholder="粘贴这一版的需求正文，用于在线预览与版本对比"
          :autosize="{ minRows: 2, maxRows: 5 }"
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
        height="210"
        :empty-text="loading ? '加载中…' : '还没有版本快照。'"
      >
      <vxe-column field="version" title="版本" width="110" />
      <vxe-column field="title" title="标题" min-width="150" />
      <vxe-column
        field="created_at"
        title="登记时间"
        width="150"
        :formatter="({ cellValue }) => formatDateTime(cellValue)"
      />
      <vxe-column field="created_by_name" title="记录人" width="90" />
      <vxe-column title="操作" width="110">
        <template #default="{ row }">
          <div class="action-cell">
            <n-button size="small" @click="preview(row)">预览</n-button>
          </div>
        </template>
      </vxe-column>
      </vxe-table>
      </div>

    <!-- 在线预览：版本快照的正文 -->
    <div v-if="previewing" class="docv-section">
      <div class="docv-sub">版本 {{ previewing.version || '—' }} 的正文快照</div>
      <pre v-if="previewing.content" class="docv-pre">{{ previewing.content }}</pre>
      <div v-else class="note note--m0">
        该版本没有保存正文快照。
        <a :href="previewing.url" target="_blank" rel="noopener">打开原文</a>
      </div>
    </div>

    <!-- 版本对比 -->
    <div class="docv-section">
      <div class="docv-sub">版本对比</div>
      <div class="docv-line">
        <n-select
          aria-label="对比旧版本"
          v-model:value="diffFrom"
          :options="versionOptions"
          placeholder="旧版本"
          class="docv-select"
        />
        <span class="docv-arrow">→</span>
        <n-select
          aria-label="对比目标"
          v-model:value="diffTo"
          :options="versionOptions"
          placeholder="目标版本"
          class="docv-select"
        />
        <n-button
          size="small"
          :loading="diffLoading"
          :disabled="!diffFrom || !diffTo || diffFrom === diffTo"
          @click="runDiff"
        >
          对比
        </n-button>
      </div>

      <div v-if="versions.length < 2" class="note docv-note-gap">
        至少需要两个版本才能对比。
      </div>

      <div v-else-if="diff" class="docv-diff">
        <div v-for="[key, f] in fieldChanges" :key="key" class="docv-field">
          <span class="docv-field-name">{{ fieldLabel(key) }}</span>
          <span class="docv-old">{{ f.from ?? '—' }}</span>
          <span class="docv-arrow">→</span>
          <span class="docv-new">{{ f.to ?? '—' }}</span>
        </div>
        <div v-if="!fieldChanges.length" class="note docv-note-gap-sm">
          标题 / 链接 / 版本号没有变化
        </div>

        <div v-if="diff.content.changed" class="docv-content-diff">
          <div class="note docv-note-gap">
            正文：+{{ diff.content.added }} 行，−{{ diff.content.removed }} 行
          </div>
          <div class="docv-ops" role="list">
            <div
              v-for="(op, i) in diff.content.ops"
              :key="i"
              class="docv-op"
              :class="`docv-op--${op.op}`"
              role="listitem"
            >
              {{ opPrefix(op.op) }} {{ op.text }}
            </div>
          </div>
          <div v-if="diff.content.truncated" class="note docv-note-gap-xs">
            （差异过长，仅显示前段）
          </div>
        </div>
        <div v-else class="note docv-note-gap-xs">正文没有变化</div>
      </div>
    </div>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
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
const form = reactive({ version: '', url: '', content: '', note: '' })
const previewing = ref(null)
const diffFrom = ref(null)
const diffTo = ref(null)
const diff = ref(null)
const diffLoading = ref(false)

const versionOptions = computed(() =>
  versions.value.map((v) => ({
    label: `${v.version || '未标版本'}（${formatDateTime(v.created_at).slice(0, 10)}）`,
    value: v.id,
  }))
)

const fieldChanges = computed(() =>
  Object.entries(diff.value?.fields || {}).filter(([, v]) => v.changed)
)

const FIELD_LABELS = { title: '标题', url: '链接', version: '版本' }
function fieldLabel(k) {
  return FIELD_LABELS[k] || k
}
function opPrefix(op) {
  return op === 'add' ? '+' : op === 'del' ? '−' : ' '
}

async function loadVersions() {
  if (!props.doc) return
  loading.value = true
  error.value = ''
  try {
    const rows = await api.docVersions(props.projectId, props.doc.id)
    versions.value = rows
    if (rows.length >= 2) {
      // 默认对比「上一版 → 最新版」
      diffTo.value = rows[0].id
      diffFrom.value = rows[1].id
      await runDiff()
    } else {
      diffFrom.value = null
      diffTo.value = null
      diff.value = null
    }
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
      content: form.content || undefined,
      note: form.note.trim() || undefined,
    })
    notify.success('新版本已登记')
    form.version = ''
    form.content = ''
    form.note = ''
    previewing.value = null
    emit('changed')
    await loadVersions()
  } catch (e) {
    error.value = errorText(e)
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

async function preview(row) {
  error.value = ''
  try {
    previewing.value = await api.docVersionDetail(props.projectId, props.doc.id, row.id)
  } catch (e) {
    error.value = errorText(e)
    notify.error(e)
  }
}

async function runDiff() {
  if (!diffFrom.value || !diffTo.value || diffFrom.value === diffTo.value) return
  diffLoading.value = true
  error.value = ''
  try {
    diff.value = await api.docVersionDiff(
      props.projectId,
      props.doc.id,
      diffFrom.value,
      diffTo.value
    )
  } catch (e) {
    error.value = errorText(e)
  } finally {
    diffLoading.value = false
  }
}

watch(
  () => [props.show, props.doc?.id],
  ([v]) => {
    if (!v || !props.doc) return
    form.version = ''
    form.url = props.doc.url || ''
    form.content = ''
    form.note = ''
    previewing.value = null
    diff.value = null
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
.docv-section {
  margin-top: var(--pm-gap-12);
}
.docv-sub {
  font-size: var(--pm-text-sm);
  font-weight: 600;
  margin-bottom: var(--pm-gap-6);
}
.docv-pre {
  margin: 0;
  padding: var(--pm-gap-8);
  background: var(--pm-layer);
  border: 1px solid var(--pm-line);
  border-radius: 6px;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: var(--pm-text-sm);
  line-height: 1.5;
  max-height: 200px;
  overflow: auto;
}
.docv-diff {
  margin-top: var(--pm-gap-8);
}
.docv-field {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-6);
  font-size: var(--pm-text-sm);
  margin: var(--pm-gap-4) 0;
  flex-wrap: wrap;
}
.docv-field-name {
  font-weight: 600;
  min-width: 44px;
}
.docv-old {
  color: var(--pm-ink-ghost);
  text-decoration: line-through;
}
.docv-new {
  color: var(--pm-ink);
}
.docv-arrow {
  color: var(--pm-ink-ghost);
}
.docv-ops {
  background: var(--pm-layer);
  border: 1px solid var(--pm-line);
  border-radius: 6px;
  padding: var(--pm-gap-6) var(--pm-gap-8);
  max-height: 220px;
  overflow: auto;
  font-size: var(--pm-text-sm);
  line-height: 1.5;
}
.docv-op {
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--pm-font-mono);
}
.docv-op--add {
  color: var(--pm-status-done-fg);
  background: var(--pm-status-done-bg);
}
.docv-op--del {
  color: var(--pm-danger-strong);
  background: var(--pm-danger-soft);
}
.docv-version-input { width: 7rem; }
.docv-flex-input { flex: 1; min-width: 10rem; }
.docv-select { width: 11rem; max-width: 100%; }
.docv-table-panel { margin-bottom: var(--pm-gap-8); }
.docv-note-gap { margin: var(--pm-gap-6) 0 0; }
.docv-note-gap-sm { margin: var(--pm-gap-4) 0; }
.docv-note-gap-xs { margin-top: var(--pm-gap-4); }
.docv-pre { font-family: var(--pm-font); }
@media (max-width: 640px) {
  .docv-select { flex: 1; width: auto; }
}
</style>
