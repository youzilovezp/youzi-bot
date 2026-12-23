<template>
  <!-- 新建 / 编辑需求：需求名必填，需求文档可选关联 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!submitting"
    preset="card"
    :bordered="false"
    :title="isEdit ? '编辑需求' : '新建需求'"
    class="pm-modal"
    :style="{ width: 'min(520px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <div class="field-row">
      <label class="field-label field-label--required" for="req-title">需求名称</label>
      <n-input
        :input-props="{ id: 'req-title', maxlength: 200, 'aria-required': 'true' }"
        v-model:value="form.title"
        placeholder="如：登录模块"
        autofocus
        @update:value="formError = ''"
      />
    </div>
    <div class="field-row">
      <span class="field-label field-label--optional">关联需求文档</span>
      <n-select
        aria-label="关联需求文档"
        v-model:value="form.doc_id"
        :options="docOptions"
        clearable
        filterable
        placeholder="可不关联，之后在「需求文档」里维护"
      />
      <p class="note req-doc-hint">只列本项目已登记的需求文档；不关联也能先建需求。</p>
    </div>
    <div v-if="isEdit" class="field-row">
      <span class="field-label field-label--optional">需求状态</span>
      <n-select
        aria-label="需求状态"
        v-model:value="form.status"
        :options="statusOptions"
      />
    </div>
    <p v-if="formError" class="field-error" role="alert">{{ formError }}</p>
    <template #footer>
      <div class="field-actions">
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
        <n-button type="primary" :loading="submitting" :disabled="submitting" @click="submit">
          {{ isEdit ? '保存' : '新建需求' }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText } from '../feedback.js'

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
const form = reactive({ title: '', doc_id: null, status: '进行中' })
const docs = ref([])
const formError = ref('')
const submitting = ref(false)

const isEdit = computed(() => Boolean(props.requirement?.id))
const docOptions = computed(() =>
  docs.value.map((d) => ({
    label: d.version ? `${d.title}（${d.version}）` : d.title,
    value: d.id,
  }))
)

watch(
  () => props.show,
  async (open) => {
    if (!open) return
    formError.value = ''
    form.title = props.requirement?.title || ''
    form.doc_id = props.requirement?.doc_id || null
    form.status = props.requirement?.status || '进行中'
    try {
      docs.value = (await api.projectDocs(props.projectId)) || []
    } catch {
      docs.value = []
    }
  }
)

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
    const saved = isEdit.value
      ? await api.updateRequirement(props.requirement.id, {
          title: form.title.trim(),
          doc_id: form.doc_id || null,
          status: form.status,
        })
      : await api.createRequirement(props.projectId, {
          title: form.title.trim(),
          doc_id: form.doc_id || null,
        })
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
.field-row {
  margin: var(--pm-gap-10) 0;
}
.req-doc-hint {
  margin: var(--pm-gap-6) 0 0;
  font-size: var(--pm-text-caption);
}
</style>
