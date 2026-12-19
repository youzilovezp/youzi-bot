<template>
  <!-- 判打回：原子表单（一轮一结论 + n 条问题，每条带责任归属与严重度）
       验收页与项目详情页共用这一份，避免两处表单行为不一致。
       草稿存 sessionStorage：误点遮罩/误关标签页回来还能接着填。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    preset="card"
    :bordered="false"
    :style="{ width: 'min(680px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <header class="rej-head">
      <h2 class="rej-title">{{ title }}</h2>
      <p class="rej-sub">
        提交后原子写入：rejection（结论）+ n 条 follow_up（问题级责任）+ 通知。
      </p>
    </header>

    <div class="note">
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
        <div class="issue-row">
          <n-input
            :input-props="{ id: `issue-title-${i}` }"
            v-model:value="issue.title"
            placeholder="问题标题（必填）"
            class="issue-title"
            maxlength="200"
            @update:value="clearError(i)"
          />
          <n-select
            v-model:value="issue.severity"
            :options="severityOptions"
            aria-label="严重度"
            class="issue-sev"
          />
          <n-select
            v-model:value="issue.responsibility"
            :options="responsibilityOptions"
            aria-label="责任归属"
            class="issue-resp"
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
            class="issue-remove"
            @click="removeIssue(i)"
          >
            删掉这条
          </n-button>
        </div>
        <div v-if="errors[i]" class="field-error" role="alert">{{ errors[i] }}</div>
      </fieldset>

      <!-- 屏幕阅读器播报汇总：提交失败时这里会读出来 -->
      <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

      <div class="rej-notify">
        本操作会通知：{{ notifyTargets }}
      </div>
      <div class="rej-foot">
        <n-button :disabled="submitting" @click="addIssue">+ 加一条问题</n-button>
        <n-space>
          <n-button :disabled="submitting" @click="requestClose">取消</n-button>
          <n-button
            type="primary"
            :loading="submitting"
            :disabled="submitting"
            @click="submit"
          >
            提交打回
          </n-button>
        </n-space>
      </div>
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
/* Plane 风格（taste/plane）：纸白底、8px 圆角、发丝线、唯一强调色。 */
.rej-head {
  margin-bottom: 12px;
}

.rej-title {
  margin: 0 0 4px;
  font-size: var(--pm-text-page);
  line-height: 26px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--pm-ink);
}

.rej-sub {
  margin: 0;
  font-size: var(--pm-text-body);
  line-height: 20px;
  color: var(--pm-ink-faint);
}

/* 每条问题：一条发丝线隔开，不再是裸的 fieldset */
.issue {
  border: 0;
  border-top: 1px solid var(--pm-line);
  padding: 12px 0 0;
  margin: 12px 0 0;
}

.issue-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.issue-title {
  flex: 1;
  min-width: 220px;
}

.issue-sev {
  width: 96px;
}

.issue-resp {
  width: 120px;
}

.issue-assignee {
  width: 150px;
}

.issue-remove {
  margin-left: auto;
}

.field-error {
  color: var(--pm-danger);
  font-size: var(--pm-text-caption);
  line-height: 14px;
  margin-top: 6px;
}

/* 通知对象：淡底一层，和表单区隔开 */
.rej-notify {
  margin-top: 14px;
  padding: 8px 12px;
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  background: var(--pm-surface);
  font-size: var(--pm-text-body);
  line-height: 20px;
  color: var(--pm-ink-soft);
}

/* 底部：次要操作在左，主操作在右 */
.rej-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--pm-line);
}

@media (max-width: 560px) {
  .rej-foot {
    flex-direction: column-reverse;
    align-items: stretch;
  }
}
</style>
