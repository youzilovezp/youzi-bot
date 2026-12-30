<template>
  <!-- 新建 / 编辑需求：需求名称 + 需求自带的文档（链接或上传文件，可选）+ 状态。
       需求与需求文档一对一：在这里填写的文档专属于这条需求，不再从文档池里选。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!submitting"
    :title="isEdit ? '编辑需求' : '新建需求'"
    description="需求与它的需求文档一对一；文档可贴链接或上传文件。"
    width="min(560px, 94vw)"
    initial-focus="#req-title"
    @update:show="onUpdateShow"
  >
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="req-title">需求名称</label>
      <YzInput
        id="req-title"
        v-model="form.title"
        :maxlength="200"
        aria-required="true"
        :status="formError ? 'error' : undefined"
        placeholder="如：登录模块"
        @update:model-value="formError = ''"
      />
    </div>

    <div class="yz-field-row">
      <span class="yz-field-label">需求文档（可选，与需求一对一）</span>
      <div class="yz-segment req-doc-mode" role="group" aria-label="文档方式">
        <button
          type="button"
          class="yz-segment__btn"
          :aria-pressed="mode === 'link'"
          @click="switchMode('link')"
        >
          贴链接
        </button>
        <button
          type="button"
          class="yz-segment__btn"
          :aria-pressed="mode === 'upload'"
          @click="switchMode('upload')"
        >
          上传文件
        </button>
      </div>

      <template v-if="mode === 'link'">
        <YzInput
          aria-label="需求文档链接"
          v-model="form.doc_url"
          placeholder="粘贴飞书/文档链接（不填则暂不关联文档）"
          clearable
          @update:model-value="formError = ''"
        />
        <p v-if="isEdit && originalDocUrl && !form.doc_url" class="yz-field-hint">
          留空保存将移除这条需求当前的需求文档。
        </p>
      </template>
      <template v-else>
        <div class="req-file-row">
          <input
            ref="fileInput"
            type="file"
            class="req-file-input"
            aria-label="需求文档文件"
            @change="onPickFile"
          />
          <span class="yz-note yz-note--inline">
            {{
              pickedFileName ||
              (originalFileName ? `当前：${originalFileName}（重新选择即替换）` : '未选择文件（可不传）')
            }}
          </span>
        </div>
      </template>

      <div class="req-version-row">
        <label class="yz-field-label" for="req-doc-version">版本号</label>
        <div class="req-version-input">
          <YzInput
            id="req-doc-version"
            aria-label="需求文档版本"
            v-model="form.doc_version"
            placeholder="如 v1.0"
            clearable
          />
        </div>
      </div>
    </div>

    <div v-if="isEdit" class="yz-field-row">
      <span class="yz-field-label">需求状态</span>
      <YzSelect aria-label="需求状态" v-model="form.status" :options="statusOptions" />
    </div>

    <p v-if="formError" class="yz-field__error" role="alert">{{ formError }}</p>

    <template #footer>
      <YzButton :disabled="submitting" @click="onUpdateShow(false)">取消</YzButton>
      <YzButton variant="primary" :loading="submitting" :disabled="submitting" @click="submit">
        {{ isEdit ? '保存' : '新建需求' }}
      </YzButton>
    </template>
  </YzModal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText } from '../feedback.js'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'
import YzModal from './ui/YzModal.vue'
import YzSelect from './ui/YzSelect.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  projectId: { type: String, required: true },
  requirement: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'saved'])

const statusOptions = [
  { label: '进行中', value: '进行中' },
  { label: '已完成', value: '已完成' },
]
const form = reactive({ title: '', doc_url: '', doc_version: '', status: '进行中' })
const mode = ref('link')
const pickedFile = ref(null)
const pickedFileName = ref('')
const fileInput = ref(null)
const formError = ref('')
const submitting = ref(false)

const isEdit = computed(() => Boolean(props.requirement?.id))
const originalDocUrl = computed(() => props.requirement?.doc_url || '')
const originalFileName = computed(() => props.requirement?.doc_file_name || '')

watch(
  () => props.show,
  (open) => {
    if (!open) return
    const r = props.requirement
    formError.value = ''
    form.title = r?.title || ''
    form.doc_url = r?.doc_url && !r.doc_url.startsWith('/api/') ? r.doc_url : ''
    form.doc_version = r?.doc_version || ''
    form.status = r?.status || '进行中'
    mode.value = r?.doc_file_name ? 'upload' : 'link'
    pickedFile.value = null
    pickedFileName.value = ''
    if (fileInput.value) fileInput.value.value = ''
  }
)

function switchMode(next) {
  mode.value = next
  formError.value = ''
}

function onPickFile(e) {
  const f = e.target?.files?.[0] || null
  pickedFile.value = f
  pickedFileName.value = f ? f.name : ''
}

function onUpdateShow(v) {
  if (!v && submitting.value) return
  emit('update:show', v)
}

async function submit() {
  if (submitting.value) return
  formError.value = ''
  if (!form.title.trim()) {
    formError.value = '请输入需求名称'
    return
  }
  submitting.value = true
  try {
    let saved
    if (isEdit.value) {
      saved = await api.updateRequirement(props.requirement.id, {
        title: form.title.trim(),
        status: form.status,
        // 上传模式下没选新文件就不动文档链接，由 upload 分支处理替换
        ...(mode.value === 'link'
          ? { doc_url: form.doc_url.trim(), doc_version: form.doc_version.trim() }
          : { doc_version: form.doc_version.trim() }),
      })
      if (mode.value === 'upload' && pickedFile.value) {
        const fd = new FormData()
        if (form.doc_version.trim()) fd.append('doc_version', form.doc_version.trim())
        fd.append('file', pickedFile.value)
        saved = await api.uploadRequirementDoc(props.requirement.id, fd)
      }
    } else {
      if (mode.value === 'upload' && pickedFile.value) {
        const fd = new FormData()
        fd.append('title', form.title.trim())
        if (form.doc_version.trim()) fd.append('doc_version', form.doc_version.trim())
        fd.append('file', pickedFile.value)
        saved = await api.createRequirementWithFile(props.projectId, fd)
      } else {
        saved = await api.createRequirement(props.projectId, {
          title: form.title.trim(),
          doc_url: form.doc_url.trim() || null,
          doc_version: form.doc_version.trim() || null,
        })
      }
    }
    emit('saved', saved)
    emit('update:show', false)
  } catch (e) {
    formError.value = errorText(e)
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.req-doc-mode {
  align-self: flex-start;
  margin-bottom: 0.5rem;
}
.req-file-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.625rem;
  margin-bottom: 0.5rem;
}
/* 原生文件框：只给最小可用的外观，保留浏览器自己的「选择文件」按钮 */
.req-file-input {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.req-version-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
.req-version-row .yz-field-label {
  margin: 0;
  white-space: nowrap;
}
.req-version-input {
  max-width: 16.25rem;
  flex: 1;
  min-width: 0;
}
.yz-note--inline {
  margin: 0;
}
</style>
