<template>
  <!-- 判打回：原子表单（一轮一结论 + n 条问题，每条带责任归属与严重度）
       验收页与项目详情页共用这一份，避免两处表单行为不一致。
       草稿存 sessionStorage：误点遮罩/误关标签页回来还能接着填。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    @update:show="onUpdateShow"
  >
    <n-card :title="title" style="width: min(680px, 92vw)">
      <div class="note">
        提交后原子写入：rejection（结论）+ n 条 follow_up（问题级责任）+ 通知。
        本操作会通知责任研发。
      </div>

      <label class="field-label" for="reject-summary">打回摘要</label>
      <n-input
        :input-props="{ id: 'reject-summary' }"
        v-model:value="form.summary"
        placeholder="用一句话说清为什么打回"
        maxlength="200"
      />

      <!-- 每条问题作为一个 fieldset，错误就地显示（不弹 alert） -->
      <fieldset
        v-for="(issue, i) in form.issues"
        :key="i"
        class="issue"
        :aria-invalid="errors[i] ? 'true' : undefined"
      >
        <legend class="sr-only">问题 {{ i + 1 }}</legend>
        <label class="field-label" :for="`issue-title-${i}`">问题 {{ i + 1 }} 标题</label>
        <div class="action-cell">
          <n-input
            :input-props="{ id: `issue-title-${i}` }"
            v-model:value="issue.title"
            placeholder="问题标题（必填）"
            style="flex: 1; min-width: 220px"
            maxlength="200"
            @update:value="clearError(i)"
          />
          <n-select
            v-model:value="issue.severity"
            :options="severityOptions"
            aria-label="严重度"
            style="width: 96px"
          />
          <n-select
            v-model:value="issue.responsibility"
            :options="responsibilityOptions"
            aria-label="责任归属"
            style="width: 120px"
          />
          <n-select
            v-if="assigneeOptions.length"
            v-model:value="issue.assignee_id"
            :options="assigneeOptions"
            placeholder="负责人（可选）"
            aria-label="负责人"
            clearable
            class="issue-assignee"
          />
          <n-button
            v-if="form.issues.length > 1"
            quaternary
            @click="removeIssue(i)"
          >
            删掉这条
          </n-button>
        </div>
        <div v-if="errors[i]" class="field-error" role="alert">{{ errors[i] }}</div>
      </fieldset>

      <!-- 屏幕阅读器播报汇总：提交失败时这里会读出来 -->
      <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

      <div class="note" style="margin-top: 10px">
        本操作会通知：{{ notifyTargets }}
      </div>
      <n-space style="margin-top: 12px">
        <n-button @click="addIssue">+ 加一条问题</n-button>
        <n-button
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          提交打回
        </n-button>
        <n-button :disabled="submitting" @click="requestClose">取消</n-button>
      </n-space>
    </n-card>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { confirm, notify } from '../feedback.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  round: { type: Object, default: null },
  /** 负责人下拉候选（不传则不渲染负责人选择器） */
  assigneeOptions: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:show', 'submitted'])

const title = computed(() =>
  props.round ? `判打回 · 第 ${props.round.round_no} 轮` : '判打回'
)
const severityOptions = ['P0', 'P1', 'P2', 'P3'].map((v) => ({ label: v, value: v }))
const responsibilityOptions = ['研发', '需求', '环境', '第三方'].map((v) => ({
  label: v,
  value: v,
}))

const draftKey = () => `pmtool_reject_draft_${props.round?.id || 'none'}`

const form = reactive({ summary: '', issues: [emptyIssue()] })
const errors = reactive([])
const submitting = ref(false)
const liveMessage = ref('')

const hasContent = computed(
  () =>
    Boolean(form.summary.trim()) ||
    form.issues.some((i) => i.title.trim() || i.assignee_id)
)

function emptyIssue() {
  return { title: '', severity: 'P2', responsibility: '研发', assignee_id: null }
}

const notifyTargets = computed(() => {
  const names = form.issues
    .map((i) => i.assignee_id)
    .filter(Boolean)
    .map((id) => {
      const opt = props.assigneeOptions.find((o) => o.value === id)
      return opt ? opt.label : id
    })
  const uniq = [...new Set(names)]
  return uniq.length ? uniq.join('、') : '该项目的接手研发（未指定负责人时按项目归属通知）'
})

// 打开时优先恢复草稿（同一轮次）；关闭后清掉
watch(
  () => props.show,
  (open) => {
    if (!open) return
    errors.length = 0
    const raw = sessionStorage.getItem(draftKey())
    if (raw) {
      try {
        const d = JSON.parse(raw)
        form.summary = d.summary || ''
        form.issues = d.issues?.length ? d.issues : [emptyIssue()]
        return
      } catch {
        /* 草稿坏了就用空表单 */
      }
    }
    form.summary = ''
    form.issues = [emptyIssue()]
  }
)

// 内容变化就存草稿（轻量，输入量不大）
watch(
  () => JSON.stringify({ summary: form.summary, issues: form.issues }),
  () => {
    if (!props.show) return
    try {
      sessionStorage.setItem(
        draftKey(),
        JSON.stringify({ summary: form.summary, issues: form.issues })
      )
    } catch {
      /* 配额满忽略 */
    }
  }
)

function addIssue() {
  form.issues.push(emptyIssue())
}

function removeIssue(i) {
  form.issues.splice(i, 1)
  errors.splice(i, 1)
}

function clearError(i) {
  if (errors[i]) errors[i] = ''
}

function validate() {
  errors.length = 0
  let ok = true
  form.issues.forEach((issue, i) => {
    if (!issue.title.trim()) {
      errors[i] = '这一条没有标题：填上或删掉它'
      ok = false
    } else if (issue.title.trim().length > 200) {
      errors[i] = '标题超过 200 字'
      ok = false
    } else {
      errors[i] = ''
    }
  })
  if (!ok) {
    liveMessage.value = '有未填写的问题标题，请补齐或删除空行'
    notify.warning(liveMessage.value)
  }
  return ok
}

async function submit() {
  if (submitting.value) return
  if (!validate()) return
  const issues = form.issues
    .map((i) => ({
      title: i.title.trim(),
      severity: i.severity,
      responsibility: i.responsibility,
      assignee_id: i.assignee_id || null,
    }))
    .filter((i) => i.title)
  submitting.value = true
  try {
    await api.rejectRound(props.round.id, {
      issues,
      summary: form.summary.trim() || null,
    })
    sessionStorage.removeItem(draftKey())
    notify.success(`已判打回，登记 ${issues.length} 条问题`)
    emit('update:show', false)
    emit('submitted')
  } catch (e) {
    // 服务端拒绝（409 重复结论 / 403 无权限）直接告诉用户原因，表单不关
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

async function requestClose() {
  if (hasContent.value) {
    const ok = await confirm({
      title: '放弃已填写的内容？',
      content: '打回内容还没提交，关闭后将保留草稿，下次打开这个轮次还能继续。',
      positiveText: '关闭',
      negativeText: '继续填写',
    })
    if (!ok) return
  }
  emit('update:show', false)
}

function onUpdateShow(v) {
  if (!v) {
    requestClose()
  } else {
    emit('update:show', true)
  }
}
</script>

<style scoped>
.issue {
  border: 0;
  padding: 0;
  margin: 10px 0 0;
}
.field-error {
  color: var(--pm-danger);
  font-size: 0.8125rem;
  margin-top: 0.25rem;
}
</style>
