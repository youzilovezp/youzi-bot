<template>
  <!-- 登记 / 编辑缺陷：所属需求必填（需求与缺陷一对多），需求来自项目的需求条目。
       支持就地新建需求（项目里还没需求时也能直接建）；关联需求文档由需求自动带出，不用手动选文档。 -->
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
          :loading="reqLoading"
          :disabled="!form.project_id || submitting"
          filterable
          clearable
          placeholder="选择需求"
          @update:value="(v) => { form.requirement_id = v; formError = '' }"
        />
        <p v-if="reqError" class="field-error" role="alert">
          需求加载失败：{{ reqError }}
        </p>
      </div>
    </div>

    <!-- 选择「新建需求」时内联输入需求名与可选文档，提交时一并建好 -->
    <div v-if="form.requirement_id === NEW_REQ" class="new-req-box">
      <label class="field-label field-label--required" for="defect-new-req-title">新需求名称</label>
      <n-input
        :input-props="{ id: 'defect-new-req-title', maxlength: 200 }"
        v-model:value="newReqTitle"
        placeholder="例如：登录模块"
        :disabled="submitting"
      />
      <template v-if="projectDocs.length">
        <span class="field-label field-label--optional">关联需求文档（可选）</span>
        <n-select
          aria-label="新需求关联文档"
          v-model:value="newReqDocId"
          :options="docOptions"
          clearable
          placeholder="可不关联文档"
          :disabled="submitting"
        />
      </template>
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

const NEW_REQ = '__new_requirement__'

const props = defineProps({
  show: { type: Boolean, default: false },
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
const reqs = ref([])
const projectDocs = ref([])
const newReqTitle = ref('')
const newReqDocId = ref(null)
const reqLoading = ref(false)
const reqError = ref('')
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
  const opts = reqs.value.map((r) => ({
    label: r.doc_title ? `${r.title}（关联：${r.doc_title}）` : r.title,
    value: r.id,
  }))
  const cur = form.requirement_id
  if (cur && cur !== NEW_REQ && !opts.some((o) => o.value === cur)) {
    opts.unshift({
      label: props.defect?.requirement_title || '当前需求',
      value: cur,
    })
  }
  if (form.project_id) {
    opts.push({ label: '＋ 新建需求', value: NEW_REQ })
  }
  return opts
})

const docOptions = computed(() =>
  projectDocs.value.map((d) => ({
    label: d.version ? `${d.title}（${d.version}）` : d.title,
    value: d.id,
  }))
)

const assigneeOptions = computed(() =>
  props.users.map((u) => ({
    label: `${u.name}（${ROLE_LABELS[u.role] || u.role}）`,
    value: u.id,
  }))
)

async function loadReqs(projectId) {
  reqs.value = []
  projectDocs.value = []
  reqError.value = ''
  if (!projectId) return
  reqLoading.value = true
  try {
    const [rs, ds] = await Promise.all([
      api.projectRequirements(projectId),
      api.projectDocs(projectId).catch(() => []),
    ])
    reqs.value = rs || []
    projectDocs.value = ds || []
  } catch (e) {
    reqError.value = errorText(e)
  } finally {
    reqLoading.value = false
  }
}

function onProjectChange(pid) {
  form.project_id = pid || null
  form.requirement_id = null
  formError.value = ''
  newReqTitle.value = ''
  newReqDocId.value = null
  loadReqs(form.project_id).then(() => {
    // 手动选了项目：该项目还没有任何需求时，自动落到「新建需求」，不让用户面对空下拉
    if (!props.defect && form.project_id && !reqs.value.length) {
      form.requirement_id = NEW_REQ
    }
  })
}

function resetFromProps() {
  formError.value = ''
  newReqTitle.value = ''
  newReqDocId.value = null
  const d = props.defect
  if (d) {
    form.project_id = d.project_id || ''
    form.requirement_id = d.requirement_id || null
    form.title = d.title || ''
    form.detail = d.detail || ''
    form.severity = d.severity || 'P2'
    form.status = d.status || '待处理'
    form.assignee_id = d.assignee_id || null
    loadReqs(form.project_id)
    return
  }
  form.project_id = props.defaultProjectId || null
  form.requirement_id = props.defaultRequirementId || null
  form.title = ''
  form.detail = ''
  form.severity = 'P2'
  form.status = '待处理'
  form.assignee_id = null
  loadReqs(form.project_id).then(() => {
    // 新建时：如果这个项目还没有任何需求，默认直接落在「新建需求」上，不让用户面对「无数据」
    if (!d && !props.defaultRequirementId && form.project_id && !reqs.value.length) {
      form.requirement_id = NEW_REQ
    }
  })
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
  let reqId = form.requirement_id
  if (!reqId || reqId === NEW_REQ) {
    const t = newReqTitle.value.trim() || (reqId === NEW_REQ ? '' : form.title.trim())
    if (reqId === NEW_REQ && !t) {
      formError.value = '请输入新需求名称'
      return
    }
    if (!reqId && t) {
      // 直接输入了标题但没选需求且项目没有需求时，不静默建需求，明确提示选需求或新建
    }
  }
  if (!reqId) {
    formError.value = '请选择所属需求，或选「新建需求」当场创建'
    return
  }
  const title = form.title.trim()
  if (!title) {
    formError.value = '标题不能为空'
    return
  }
  submitting.value = true
  try {
    if (reqId === NEW_REQ) {
      const created = await api.createRequirement(form.project_id, {
        title: newReqTitle.value.trim(),
        doc_id: newReqDocId.value || null,
      })
      reqId = created.id
    }
    const payload = {
      requirement_id: reqId,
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
.new-req-box {
  margin: var(--pm-gap-10) 0;
  padding: var(--pm-gap-10) var(--pm-gap-12);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  background: var(--pm-canvas);
}
.new-req-box .field-label {
  display: block;
  margin-bottom: var(--pm-gap-6);
}
.new-req-box .field-label--optional {
  margin-top: var(--pm-gap-10);
}
</style>
