<template>
  <!-- 新建快速跟进工单（日常 / 线上 / 客户来源）。
       验收打回的问题由验收页「判打回」自动生成，不在这里建。
       在看板「本空间全部项目」下点「添加卡片」时，默认把工单挂进当前空间的项目；
       空间还没有项目时可直接在这里新建项目（落进当前空间），不再出现「存进库里却不在本空间显示」的情况。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    preset="card"
    :bordered="false"
    title="新建工单"
    class="pm-modal"
    :style="{ width: 'min(560px, 94vw)' }"
    @update:show="onUpdateShow"
  >
      <p class="note">
        登记日常、线上或客户反馈的问题；验收打回产生的问题会自动生成。
        <template v-if="spaceName">当前范围：{{ spaceName }}。</template>
      </p>

      <div class="field-row">
        <label class="field-label field-label--required" for="create-fu-title">标题</label>
        <n-input
          :input-props="{ id: 'create-fu-title', maxlength: 200, 'aria-required': 'true', 'aria-invalid': formError ? 'true' : undefined }"
          v-model:value="form.title"
          placeholder="如：列表分页文案写错"
          autofocus
          @update:value="formError = ''"
        />
        <p v-if="formError" class="field-error" role="alert">{{ formError }}</p>
      </div>

      <div class="field-grid">
        <div>
          <span class="field-label field-label--required">来源</span>
          <n-select
            aria-label="新建工单来源"
            v-model:value="form.source"
            :options="sourceOptions"
          />
        </div>
        <div>
          <span class="field-label field-label--required">严重度</span>
          <n-select
            aria-label="新建工单严重度"
            v-model:value="form.severity"
            :options="severityOptions"
          />
        </div>
      </div>

      <div class="field-grid">
        <div>
          <span class="field-label field-label--required">所属项目</span>
          <n-select
            aria-label="新建工单所属项目"
            v-model:value="form.project_id"
            :options="projectOptions"
            :loading="loadingOptions"
            filterable
            placeholder="请选择所属项目"
            @update:value="onProjectPicked"
          />
          <!-- 当前空间没有项目时直接提示：所属项目必选，空空间需先建项目 -->
          <p
            v-if="spaceId && !inSpaceProjects.length && canCreateProject"
            class="space-hint"
          >
            「{{ spaceName }}」里还没有项目，直接在当前空间新建一个项目再挂卡片。
          </p>
          <p
            v-else-if="spaceId && !inSpaceProjects.length"
            class="space-hint"
          >
            「{{ spaceName }}」里还没有项目，请联系 PM 或管理员先建项目；现在建单不会出现在本空间。
          </p>
          <p
            v-else-if="spaceId && !form.project_id"
            class="space-hint"
          >
            请选择所属项目，否则工单不会出现在「{{ spaceName }}」空间里。
          </p>
        </div>
        <div>
          <span class="field-label field-label--required">负责人</span>
          <n-select
            aria-label="新建工单负责人"
            v-model:value="form.assignee_id"
            :options="userOptions"
            :loading="loadingOptions"
            filterable
            placeholder="请选择负责人"
          />
        </div>
      </div>

      <!-- 卡片定位 = 需求下的任务：关联到项目下的需求；需求文档由需求自动带出 -->
      <div class="field-row">
        <span class="field-label field-label--required">所属需求</span>
        <n-select
          aria-label="新建工单所属需求"
          v-model:value="form.requirement_id"
          :options="requirementOptions"
          :loading="reqLoading"
          :disabled="!form.project_id"
          filterable
          placeholder="请选择所属需求"
          @update:value="(v) => { form.requirement_id = v; if (v === NEW_REQ_VALUE) newReqDocUrl = '' }"
        />
        <p v-if="currentRequirementDoc" class="req-doc-tip">
          需求文档：<span class="req-doc-name">{{ currentRequirementDoc }}</span>
        </p>
        <p v-else-if="form.project_id && form.requirement_id && form.requirement_id !== NEW_REQ_VALUE" class="note req-doc-tip">
          这条需求还没关联需求文档。
        </p>
      </div>

      <div v-if="form.requirement_id === NEW_REQ_VALUE" class="field-row new-project-row">
        <label class="field-label field-label--required" for="create-new-req-title">新需求名称</label>
        <n-input
          :input-props="{ id: 'create-new-req-title', maxlength: 200 }"
          v-model:value="newReqTitle"
          placeholder="输入需求名称"
        />
        <span class="field-label field-label--optional" style="margin-top: 8px">需求文档链接（可选）</span>
        <n-input
          aria-label="新需求文档链接"
          v-model:value="newReqDocUrl"
          placeholder="粘贴需求文档链接（可不填）"
        />
      </div>

      <!-- 选择「新建项目」时显示：项目建在当前空间里，卡片挂到新项目下 -->
      <div v-if="creatingNewProject" class="field-row new-project-row">
        <label class="field-label field-label--required" for="create-new-project-name">
          新项目名（建在「{{ spaceName }}」下）
        </label>
        <n-input
          :input-props="{ id: 'create-new-project-name', maxlength: 200, 'aria-required': 'true' }"
          v-model:value="newProjectName"
          placeholder="输入项目名"
        />
      </div>

      <div class="field-row">
        <label class="field-label field-label--optional" for="create-fu-detail">详情</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'create-fu-detail' }"
          v-model:value="form.detail"
          placeholder="复现步骤、环境、期望结果"
          :autosize="{ minRows: 3, maxRows: 6 }"
        />
      </div>
    <template #footer>
      <div class="field-actions">
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
        <n-button
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          {{ submitting && creatingNewProject ? '正在建项目…' : '建好工单' }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { currentUser } from '../auth.js'
import { errorText, notify } from '../feedback.js'
import { ROLE_LABELS } from '../terms.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  defaultProjectId: { type: String, default: '' },
  defaultRequirementId: { type: String, default: '' },
  /** 当前看板选中的空间（「本空间全部项目」时就是空间范围本身） */
  spaceId: { type: String, default: '' },
  spaceName: { type: String, default: '' },
  /** 当前空间里的项目 [{ id, name }] */
  spaceProjects: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:show', 'created'])

const sourceOptions = [
  { label: '日常', value: '日常' },
  { label: '线上', value: '线上' },
  { label: '客户', value: '客户' },
]
const severityOptions = [
  { label: 'P0 · 阻塞', value: 'P0' },
  { label: 'P1 · 严重', value: 'P1' },
  { label: 'P2 · 一般', value: 'P2' },
  { label: 'P3 · 轻微', value: 'P3' },
]

/** 特殊选项：在当前空间里先建一个项目，再把工单挂进去 */
const NEW_PROJECT_VALUE = '__new_project__'
const NEW_REQ_VALUE = '__new_requirement__'

const form = reactive({
  title: '',
  detail: '',
  source: '日常',
  severity: 'P2',
  project_id: '',
  requirement_id: '',
  assignee_id: '',
})
const requirements = ref([])
const reqLoading = ref(false)
const newReqTitle = ref('')
const newReqDocUrl = ref('')
const allProjects = ref([])
const userOptions = ref([])
const loadingOptions = ref(false)
const submitting = ref(false)
const formError = ref('')
const newProjectName = ref('')

/** 当前空间里的项目（优先用父组件实时传入的 spaceProjects，保证刚建的项目立即可见） */
const inSpaceProjects = computed(() => props.spaceProjects || [])

/** 能不能建项目：与后端 POST /api/projects 规则一致（PM 或 管理员） */
const canCreateProject = computed(() => {
  const role = currentUser.value?.role
  return role === 'pm' || role === 'lead' || Boolean(currentUser.value?.is_admin)
})

const projectOptions = computed(() => {
  if (props.spaceId) {
    const opts = inSpaceProjects.value.map((p) => ({ label: p.name, value: p.id }))
    // 链接里指定了 defaultProjectId、但不在当前空间时补上，避免显示 UUID
    if (props.defaultProjectId && !opts.some((o) => o.value === props.defaultProjectId)) {
      const found = allProjects.value.find((p) => p.id === props.defaultProjectId)
      if (found) opts.push({ label: `${found.name}（其他空间）`, value: found.id })
    }
    if (canCreateProject.value) {
      opts.push({ label: '＋ 在当前空间新建项目', value: NEW_PROJECT_VALUE })
    }
    return opts
  }
  return allProjects.value.map((p) => ({ label: p.name, value: p.id }))
})

const requirementOptions = computed(() => {
  if (!form.project_id) return []
  if (form.project_id === NEW_PROJECT_VALUE) {
    // 新建项目还没有任何需求：只能先新建一条需求
    return [{ label: '＋ 新建需求', value: NEW_REQ_VALUE }]
  }
  const opts = requirements.value.map((r) => ({
    label: r.doc_title ? `${r.title}（${r.doc_title}）` : r.title,
    value: r.id,
  }))
  opts.push({ label: '＋ 新建需求', value: NEW_REQ_VALUE })
  return opts
})
const currentRequirementDoc = computed(() => {
  const r = requirements.value.find((x) => x.id === form.requirement_id)
  return r?.doc_title || ''
})

async function loadProjectRequirements(projectId) {
  requirements.value = []
  if (!projectId || projectId === NEW_PROJECT_VALUE) return
  reqLoading.value = true
  try {
    const rs = await api.projectRequirements(projectId)
    requirements.value = rs || []
  } catch {
    requirements.value = []
  } finally {
    reqLoading.value = false
  }
}

/** 项目变了（或首次打开）：重置需求选择，并默认带出第一条已有需求 / 「＋ 新建需求」 */
async function syncProjectRequirements(projectId, preferredId = '') {
  form.requirement_id = ''
  newReqTitle.value = ''
  newReqDocUrl.value = ''
  if (!projectId) {
    requirements.value = []
    return
  }
  if (projectId === NEW_PROJECT_VALUE) {
    requirements.value = []
    form.requirement_id = NEW_REQ_VALUE
    return
  }
  await loadProjectRequirements(projectId)
  if (preferredId && requirements.value.some((r) => r.id === preferredId)) {
    form.requirement_id = preferredId
  } else if (requirements.value.length) {
    form.requirement_id = requirements.value[0].id
  } else {
    form.requirement_id = NEW_REQ_VALUE
  }
}

function onProjectPicked(pid) {
  form.project_id = pid || ''
  formError.value = ''
  syncProjectRequirements(form.project_id)
}

const creatingNewProject = computed(() => form.project_id === NEW_PROJECT_VALUE)

const hasContent = computed(() => Boolean(
  form.title.trim() ||
  form.detail.trim() ||
  form.project_id ||
  form.requirement_id ||
  form.assignee_id ||
  form.source !== '日常' ||
  form.severity !== 'P2'
))

function reset() {
  form.title = ''
  form.detail = ''
  form.source = '日常'
  form.severity = 'P2'
  // 默认挂项目：当前项目 → 当前空间的第一个项目；空间没项目时能建项目就新建一个
  if (props.defaultProjectId) {
    form.project_id = props.defaultProjectId
  } else if (props.spaceId) {
    if (inSpaceProjects.value.length) {
      form.project_id = inSpaceProjects.value[0].id
    } else if (canCreateProject.value) {
      form.project_id = NEW_PROJECT_VALUE
    } else {
      form.project_id = ''
    }
  } else {
    form.project_id = ''
  }
  newProjectName.value = props.spaceName ? `${props.spaceName}项目` : '新项目'
  newReqTitle.value = ''
  newReqDocUrl.value = ''
  // 负责人必选：默认就是当前登录人自己
  form.assignee_id = currentUser.value?.user_id || currentUser.value?.id || ''
  formError.value = ''
  syncProjectRequirements(form.project_id, props.defaultRequirementId)
}

async function loadOptions() {
  loadingOptions.value = true
  try {
    // 每次都刷新项目：刚建的项目不能在下次打开弹窗时看不到
    const [projects, users] = await Promise.all([api.projects(), api.users()])
    allProjects.value = projects || []
    userOptions.value = (users || []).map((u) => ({
      label: `${u.name}（${ROLE_LABELS[u.role] || u.role}）`,
      value: u.id,
    }))
    if (!form.assignee_id) {
      form.assignee_id = currentUser.value?.user_id || currentUser.value?.id || ''
    }
    // 首屏可能还没拿到空间里的项目（如看板范围是「全部项目」）：
    // 候选项回来后补一个默认项目（当前项目 → 项目列表第一个），必选不至于空着
    if (!form.project_id) {
      const fallback = props.defaultProjectId || allProjects.value[0]?.id || ''
      if (fallback) {
        form.project_id = fallback
        syncProjectRequirements(fallback, props.defaultRequirementId)
      }
    }
  } catch (e) {
    // 候选拉不到不挡建单，提交时会提示必选缺失
    console.warn('新建工单候选加载失败', e)
  } finally {
    loadingOptions.value = false
  }
}

function onUpdateShow(v) {
  if (!v && submitting.value) return
  emit('update:show', v)
}

watch(
  () => props.show,
  (open) => {
    if (!open) return
    reset()
    loadOptions()
  }
)

async function submit() {
  if (submitting.value) return
  formError.value = ''
  const title = form.title.trim()
  if (!title) {
    formError.value = '标题不能为空'
    return
  }
  if (!form.project_id) {
    formError.value = '请选择所属项目'
    return
  }
  if (!form.assignee_id) {
    formError.value = '请选择负责人'
    return
  }
  if (!form.requirement_id) {
    formError.value = '请选择所属需求'
    return
  }
  let projectId = form.project_id

  submitting.value = true
  try {
    if (creatingNewProject.value) {
      const pname = newProjectName.value.trim()
      if (!pname) {
        formError.value = '请输入新项目名'
        submitting.value = false
        return
      }
      const proj = await api.createProject({
        name: pname,
        space_id: props.spaceId || undefined,
      })
      projectId = proj.id
    }
    let requirementId = form.requirement_id || undefined
    if (requirementId === NEW_REQ_VALUE) {
      const rtitle = newReqTitle.value.trim()
      if (!rtitle) {
        formError.value = '请输入新需求名称'
        submitting.value = false
        return
      }
      // 新建项目刚建好时没有需求列表请求，直接拿 projectId 建需求
      const createdReq = await api.createRequirement(projectId, {
        title: rtitle,
        doc_url: newReqDocUrl.value.trim() || null,
      })
      requirementId = createdReq.id
    }
    const res = await api.createFollowUp({
      title,
      detail: form.detail.trim() || undefined,
      source: form.source,
      severity: form.severity,
      project_id: projectId,
      requirement_id: requirementId,
      assignee_id: form.assignee_id || undefined,
    })
    notify.success(`已创建工单 ${res.code || ''}`.trim())
    emit('created', { ...res, project_id: projectId || null })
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
.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--pm-gap-12);
  margin: var(--pm-gap-10) 0;
}
.space-hint {
  margin: var(--pm-gap-6) 0 0;
  font-size: var(--pm-text-caption);
  line-height: 1.5;
  color: var(--pm-warning);
}
.new-project-row {
  padding: var(--pm-gap-10) var(--pm-gap-12);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  background: var(--pm-canvas);
}
@media (max-width: 560px) {
  .field-grid {
    grid-template-columns: 1fr;
  }
}
.req-doc-tip {
  margin: var(--pm-gap-6) 0 0;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.req-doc-name {
  color: var(--pm-accent);
}
</style>
