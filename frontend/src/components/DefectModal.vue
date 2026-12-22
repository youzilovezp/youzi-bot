<template>
  <!-- 登记 / 编辑缺陷：所属需求必填（需求与缺陷一对多），
       项目与空间从需求反查，不让用户再选一遍重复的层级。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!submitting"
    preset="card"
    :bordered="false"
    :title="isEdit ? '编辑缺陷' : '登记缺陷'"
    class="pm-modal"
    :style="{ width: 'min(560px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <div class="field-grid">
      <div>
        <span class="field-label field-label--required">所属项目</span>
        <n-select
          v-if="!isEdit"
          aria-label="所属项目"
          :value="form.project_id"
          :options="projectOptions"
          :disabled="submitting"
          filterable
          clearable
          placeholder="选择项目"
          @update:value="onProjectChange"
        />
        <p v-else class="defect-readonly">{{ defect?.project_name || '—' }}</p>
      </div>
      <div>
        <span class="field-label field-label--required">所属需求</span>
        <n-select
          aria-label="所属需求"
          :value="form.requirement_id"
          :options="requirementOptions"
          :loading="docsLoading"
          :disabled="!form.project_id || docsLoading || submitting"
          filterable
          clearable
          placeholder="选择需求"
          @update:value="(v) => { form.requirement_id = v; formError = '' }"
        />
        <p v-if="docsError" class="field-error" role="alert">
          需求加载失败：{{ docsError }}
        </p>
        <p
          v-else-if="form.project_id && !docsLoading && !docs.length"
          class="note defect-doc-hint"
        >
          这个项目还没有需求文档，先
          <router-link
            class="defect-doc-link"
            :to="{ path: `/projects/${form.project_id}`, query: { tab: 'docs' } }"
          >
            去登记需求文档
          </router-link>
          。
        </p>
      </div>
    </div>

    <div class="field-row">
      <label class="field-label field-label--required" for="defect-title">标题</label>
      <n-input
        :input-props="{
          id: 'defect-title',
          maxlength: 200,
          'aria-required': 'true',
          'aria-invalid': formError ? 'true' : undefined,
        }"
        v-model:value="form.title"
        placeholder="如：登录页小屏下横向滚动"
        @update:value="formError = ''"
      />
    </div>

    <div class="field-grid">
      <div>
        <span class="field-label field-label--required">严重度</span>
        <n-select
          aria-label="缺陷严重度"
          v-model:value="form.severity"
          :options="severityOptions"
          :disabled="submitting"
        />
      </div>
      <div v-if="isEdit">
        <span class="field-label field-label--required">状态</span>
        <n-select
          aria-label="缺陷状态"
          v-model:value="form.status"
          :options="statusOptions"
          :disabled="submitting"
        />
      </div>
      <div v-else>
        <span class="field-label field-label--optional">负责人</span>
        <n-select
          aria-label="缺陷负责人"
          v-model:value="form.assignee_id"
          :options="assigneeOptions"
          filterable
          clearable
          placeholder="不选则未指派"
          :disabled="submitting"
        />
      </div>
    </div>

    <div v-if="isEdit" class="field-row">
      <span class="field-label field-label--optional">负责人</span>
      <n-select
        aria-label="缺陷负责人"
        v-model:value="form.assignee_id"
        :options="assigneeOptions"
        filterable
        clearable
        placeholder="不选则未指派"
        :disabled="submitting"
      />
    </div>

    <div class="field-row">
      <label class="field-label field-label--optional" for="defect-detail">详情</label>
      <n-input
        type="textarea"
        :input-props="{ id: 'defect-detail' }"
        v-model:value="form.detail"
        placeholder="复现步骤、环境、期望结果（可不填）"
        :autosize="{ minRows: 3, maxRows: 6 }"
      />
    </div>

    <p v-if="formError" class="field-error" role="alert">{{ formError }}</p>

    <template #footer>
      <div class="field-actions">
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
        <n-button
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          {{ isEdit ? '保存' : '登记缺陷' }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText } from '../feedback.js'
import { ROLE_LABELS } from '../terms.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 编辑时传入缺陷行；新建时为 null */
  defect: { type: Object, default: null },
  projects: { type: Array, default: () => [] },
  users: { type: Array, default: () => [] },
  defaultProjectId: { type: String, default: '' },
  defaultRequirementId: { type: String, default: '' },
})
const emit = defineEmits(['update:show', 'saved'])

const severityOptions = [
  { label: 'P0 · 阻塞', value: 'P0' },
  { label: 'P1 · 严重', value: 'P1' },
  { label: 'P2 · 一般', value: 'P2' },
  { label: 'P3 · 轻微', value: 'P3' },
]
const statusOptions = [
  { label: '待处理', value: '待处理' },
  { label: '处理中', value: '处理中' },
  { label: '已关闭', value: '已关闭' },
]

const form = reactive({
  project_id: null,
  requirement_id: null,
  title: '',
  detail: '',
  severity: 'P2',
  status: '待处理',
  assignee_id: null,
})
const docs = ref([])
const docsLoading = ref(false)
const docsError = ref('')
const submitting = ref(false)
const formError = ref('')

const isEdit = computed(() => Boolean(props.defect?.id))

const projectOptions = computed(() =>
  props.projects.map((p) => ({
    label: p.space_name ? `${p.name}（${p.space_name}）` : p.name,
    value: p.id,
  }))
)

const requirementOptions = computed(() => {
  const opts = docs.value.map((d) => ({
    label: d.version ? `${d.title}（${d.version}）` : d.title,
    value: d.id,
  }))
  // 编辑时当前需求可能因为接口失败没加载出来：至少保留当前这一项，别显示原始 id
  const cur = props.defect?.requirement_id
  if (cur && !opts.some((o) => o.value === cur)) {
    opts.unshift({
      label: props.defect.requirement_title || '当前需求',
      value: cur,
    })
  }
  return opts
})

const assigneeOptions = computed(() =>
  props.users.map((u) => ({
    label: `${u.name}（${ROLE_LABELS[u.role] || u.role}）`,
    value: u.id,
  }))
)

async function loadDocs(projectId) {
  docs.value = []
  docsError.value = ''
  if (!projectId) return
  docsLoading.value = true
  try {
    docs.value = (await api.projectDocs(projectId)) || []
  } catch (e) {
    docsError.value = errorText(e)
  } finally {
    docsLoading.value = false
  }
}

function onProjectChange(pid) {
  form.project_id = pid || null
  form.requirement_id = null
  formError.value = ''
  loadDocs(form.project_id)
}

function resetFromProps() {
  formError.value = ''
  const d = props.defect
  if (d) {
    form.project_id = d.project_id || ''
    form.requirement_id = d.requirement_id || null
    form.title = d.title || ''
    form.detail = d.detail || ''
    form.severity = d.severity || 'P2'
    form.status = d.status || '待处理'
    form.assignee_id = d.assignee_id || null
    loadDocs(form.project_id)
    return
  }
  form.project_id = props.defaultProjectId || null
  form.requirement_id = props.defaultRequirementId || null
  form.title = ''
  form.detail = ''
  form.severity = 'P2'
  form.status = '待处理'
  form.assignee_id = null
  if (form.project_id) loadDocs(form.project_id)
  else docs.value = []
}

watch(
  () => props.show,
  (open) => {
    if (open) resetFromProps()
  }
)

function onUpdateShow(v) {
  if (!v && submitting.value) return
  emit('update:show', v)
}

async function submit() {
  if (submitting.value) return
  formError.value = ''
  if (!form.project_id) {
    formError.value = '请先选择所属项目'
    return
  }
  if (!form.requirement_id) {
    formError.value = '请选择所属需求（缺陷必须挂在一条需求下）'
    return
  }
  const title = form.title.trim()
  if (!title) {
    formError.value = '标题不能为空'
    return
  }
  submitting.value = true
  try {
    const payload = {
      requirement_id: form.requirement_id,
      title,
      detail: form.detail.trim() || null,
      severity: form.severity,
      assignee_id: form.assignee_id || null,
    }
    const saved = isEdit.value
      ? await api.updateDefect(props.defect.id, { ...payload, status: form.status })
      : await api.createDefect(payload)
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
.defect-readonly {
  margin: 0;
  padding: 6px 0;
  font-size: var(--pm-text-body);
  color: var(--pm-ink-soft);
}
.defect-doc-hint {
  margin: var(--pm-gap-6) 0 0;
  font-size: var(--pm-text-caption);
  line-height: 1.5;
}
.defect-doc-link {
  color: var(--pm-accent);
}
</style>
