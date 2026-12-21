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
        提交后这一轮就算打回了，下面登记的每个问题都会变成一张待处理工单。
      </p>
    </header>

    <div class="note">
      本操作会通知责任研发。
    </div>
      <label class="field-label field-label--required" for="reject-summary">打回摘要</label>
      <n-input
        :input-props="{ id: 'reject-summary' }"
        v-model:value="form.summary"
        placeholder="用一句话说清为什么打回"
        maxlength="200"
      />

      <!-- 打回原因分类（rejection.reason_category）：口径表要求的字段，
           后端一直收，但表单之前不采集 —— 只能落在摘要自由文本里，统计不了。 -->
      <span class="field-label">打回原因分类</span>
      <n-select
        v-model:value="form.reason_category"
        :options="reasonCategoryOptions"
        aria-label="打回原因分类"
        placeholder="选一个或自己写，如：功能缺陷"
        filterable
        tag
        clearable
        style="max-width: 280px"
      />

      <!-- 每条问题作为一个 fieldset，错误就地显示（不弹 alert） -->
      <fieldset
        v-for="(issue, i) in form.issues"
        :key="i"
        class="issue"
        :aria-invalid="errors[i] ? 'true' : undefined"
      >
        <legend class="sr-only">问题 {{ i + 1 }}</legend>
        <label class="field-label field-label--required" :for="`issue-title-${i}`">
          问题 {{ i + 1 }}
        </label>
        <div class="issue-row">
          <n-input
            :input-props="{ id: `issue-title-${i}` }"
            v-model:value="issue.title"
            placeholder="一句话说清是什么问题"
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
            aria-label="问题出在谁身上"
            class="issue-resp"
          />
          <n-select
            v-if="assigneeOptions.length"
            v-model:value="issue.assignee_id"
            :options="assigneeOptions"
            placeholder="默认是这版的负责人"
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
        <!-- 问题详情（follow_up.detail）：复现步骤 / 补充说明，可选 -->
        <label class="field-label field-label--optional" :for="`issue-detail-${i}`">
          问题 {{ i + 1 }} 的细节
        </label>
        <n-input
          :input-props="{ id: `issue-detail-${i}` }"
          v-model:value="issue.detail"
          type="textarea"
          placeholder="补充复现步骤或说明（可选）"
          :autosize="{ minRows: 1, maxRows: 4 }"
        />
        <div v-if="errors[i]" class="field-error" role="alert">{{ errors[i] }}</div>
      </fieldset>

      <!-- 屏幕阅读器播报汇总：提交失败时这里会读出来 -->
      <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

      <div class="rej-notify">
        本操作会通知：{{ notifyTargets }}
      </div>
      <div class="rej-foot">
        <n-button :disabled="submitting" @click="addIssue">+ 加一条问题</n-button>
        <div class="field-actions">
          <n-button :disabled="submitting" @click="requestClose">取消</n-button>
          <n-button
            type="primary"
            :loading="submitting"
            :disabled="submitting"
            @click="submit"
          >
            打回并生成工单
          </n-button>
        </div>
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
// 严重度：P 级本身是内部代号，界面上必须说清每一级意味着什么，
// 否则「P1 比 P2 严重」对不熟悉这套约定的人没有任何信息量。
const severityOptions = [
  { label: 'P0 · 挡着别人干活', value: 'P0' },
  { label: 'P1 · 严重', value: 'P1' },
  { label: 'P2 · 一般', value: 'P2' },
  { label: 'P3 · 轻微', value: 'P3' },
]
// 「问题出在谁身上」：说清是问题本身的归属，不是「谁没做好」。
const responsibilityOptions = [
  { label: '研发（代码/实现）', value: '研发' },
  { label: '需求（需求本身有问题）', value: '需求' },
  { label: '环境（环境/部署导致）', value: '环境' },
  { label: '第三方（外部依赖）', value: '第三方' },
]
// 打回原因分类：后端只限 64 字、无枚举（docs/11 的示例是「功能缺陷 / 环境问题」）。
// 给几个常用项 + tag 可自由输入 —— 不会把人卡在没覆盖的选项上。
const reasonCategoryOptions = ['功能缺陷', '环境问题', '需求问题', '体验问题'].map((v) => ({
  label: v,
  value: v,
}))

const draftKey = () => `pmtool_reject_draft_${props.round?.id || 'none'}`

const form = reactive({ reason_category: null, summary: '', issues: [emptyIssue()] })
const errors = reactive([])
const submitting = ref(false)
const liveMessage = ref('')

const hasContent = computed(
  () =>
    Boolean(form.summary.trim() || form.reason_category) ||
    form.issues.some((i) => i.title.trim() || i.detail?.trim() || i.assignee_id)
)

function emptyIssue() {
  return {
    title: '',
    detail: '',
    severity: 'P2',
    responsibility: '研发',
    assignee_id: null,
  }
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
  return uniq.length ? uniq.join('、') : '这版的接手研发（不选负责人时默认归他）'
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
        form.reason_category = d.reason_category || null
        // 旧草稿没有 detail 字段：逐条补默认值，别让 n-input 拿到 undefined
        form.issues = d.issues?.length
          ? d.issues.map((x) => ({ ...emptyIssue(), ...x }))
          : [emptyIssue()]
        return
      } catch {
        /* 草稿坏了就用空表单 */
      }
    }
    form.summary = ''
    form.reason_category = null
    form.issues = [emptyIssue()]
  }
)

// 内容变化就存草稿（轻量，输入量不大）
watch(
  () =>
    JSON.stringify({
      reason_category: form.reason_category,
      summary: form.summary,
      issues: form.issues,
    }),
  () => {
    if (!props.show) return
    try {
      sessionStorage.setItem(
        draftKey(),
        JSON.stringify({
          reason_category: form.reason_category,
          summary: form.summary,
          issues: form.issues,
        })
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
      detail: i.detail?.trim() || null,
      severity: i.severity,
      responsibility: i.responsibility,
      assignee_id: i.assignee_id || null,
    }))
    .filter((i) => i.title)
  submitting.value = true
  try {
    await api.rejectRound(props.round.id, {
      issues,
      reason_category: form.reason_category || null,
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
  margin-bottom: var(--pm-gap-12);
}

.rej-title {
  margin: 0 0 var(--pm-gap-4);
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
  padding: var(--pm-gap-12) 0 0;
  margin: var(--pm-gap-12) 0 0;
}

.issue-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--pm-gap-8);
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

/* 通知对象：淡底一层，和表单区隔开 */
.rej-notify {
  margin-top: var(--pm-gap-14);
  padding: var(--pm-gap-8) var(--pm-gap-12);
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
  gap: var(--pm-gap-16);
  margin-top: var(--pm-gap-14);
  padding-top: 14px;
  border-top: 1px solid var(--pm-line);
}
/* 动作区嵌在 .rej-foot 里（左边是「+ 加一条问题」），
   所以不要外层的上边距 —— 否则底部会多出一截空白。 */
.rej-foot .field-actions {
  margin-top: 0;
}

@media (max-width: 560px) {
  .rej-foot {
    flex-direction: column-reverse;
    align-items: stretch;
  }
}
</style>
