<template>
  <!-- 新建快速跟进工单（日常 / 线上 / 客户来源）。
       验收打回的问题由验收页「判打回」自动生成，不在这里建。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    @update:show="onUpdateShow"
  >
    <n-card title="新建工单" style="width: min(560px, 94vw)">
      <div class="note">
        日常、线上、客户那边发现的问题在这里登记。验收判打回的问题会自动生成，不用手填。
        不选负责人的话，这张工单默认就是你的。
      </div>

      <div class="field-row">
        <label class="field-label" for="create-fu-title">标题</label>
        <n-input
          :input-props="{ id: 'create-fu-title', maxlength: 200 }"
          v-model:value="form.title"
          placeholder="一句话说清问题，如：列表分页文案写错"
        />
      </div>

      <div class="field-grid">
        <div>
          <span class="field-label">来源</span>
          <n-select
            aria-label="新建工单来源"
            v-model:value="form.source"
            :options="sourceOptions"
          />
        </div>
        <div>
          <span class="field-label">严重度</span>
          <n-select
            aria-label="新建工单严重度"
            v-model:value="form.severity"
            :options="severityOptions"
          />
        </div>
      </div>

      <div class="field-grid">
        <div>
          <span class="field-label">所属项目（可选）</span>
          <n-select
            aria-label="新建工单所属项目"
            v-model:value="form.project_id"
            :options="projectOptions"
            :loading="loadingOptions"
            filterable
            clearable
            placeholder="不关联项目"
          />
        </div>
        <div>
          <span class="field-label">负责人</span>
          <n-select
            aria-label="新建工单负责人"
            v-model:value="form.assignee_id"
            :options="userOptions"
            :loading="loadingOptions"
            filterable
            clearable
            placeholder="默认就是你自己"
          />
        </div>
      </div>

      <div class="field-row">
        <label class="field-label" for="create-fu-detail">详情（可选）</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'create-fu-detail' }"
          v-model:value="form.detail"
          placeholder="复现步骤、环境、期望结果"
          :autosize="{ minRows: 3, maxRows: 6 }"
        />
      </div>

      <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>

      <n-space style="margin-top: 14px">
        <n-button
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          创建工单
        </n-button>
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
      </n-space>
    </n-card>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { ROLE_LABELS } from '../terms.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  defaultProjectId: { type: String, default: '' },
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

const form = reactive({
  title: '',
  detail: '',
  source: '日常',
  severity: 'P2',
  project_id: '',
  assignee_id: '',
})
const projectOptions = ref([])
const userOptions = ref([])
const loadingOptions = ref(false)
const submitting = ref(false)
const formError = ref('')

const hasContent = computed(() => Boolean(
  form.title.trim() ||
  form.detail.trim() ||
  form.project_id ||
  form.assignee_id ||
  form.source !== '日常' ||
  form.severity !== 'P2'
))

function reset() {
  form.title = ''
  form.detail = ''
  form.source = '日常'
  form.severity = 'P2'
  form.project_id = props.defaultProjectId || ''
  form.assignee_id = ''
  formError.value = ''
}

async function loadOptions() {
  if (projectOptions.value.length || userOptions.value.length) return
  loadingOptions.value = true
  try {
    const [projects, users] = await Promise.all([api.projects(), api.users()])
    projectOptions.value = (projects || []).map((p) => ({
      label: p.name,
      value: p.id,
    }))
    userOptions.value = (users || []).map((u) => ({
      label: `${u.name}（${ROLE_LABELS[u.role] || u.role}）`,
      value: u.id,
    }))
  } catch (e) {
    // 候选拉不到不挡建单：项目和负责人都是可选项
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
  submitting.value = true
  try {
    const res = await api.createFollowUp({
      title,
      detail: form.detail.trim() || undefined,
      source: form.source,
      severity: form.severity,
      project_id: form.project_id || undefined,
      assignee_id: form.assignee_id || undefined,
    })
    notify.success(`已创建工单 ${res.code || ''}`.trim())
    emit('created', res)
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
@media (max-width: 560px) {
  .field-grid {
    grid-template-columns: 1fr;
  }
}
</style>
