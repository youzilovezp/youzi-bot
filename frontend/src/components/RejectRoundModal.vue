<template>
  <!-- 判打回：原子表单（一轮一结论 + n 条问题，每条带责任归属与严重度）
       验收页与项目详情页共用这一份，避免两处表单行为不一致。
       草稿存 sessionStorage：误点遮罩/误关标签页回来还能接着填。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    preset="card"
    :bordered="false"
    class="pm-modal"
    :style="{ width: 'min(680px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <template #header>
      <div class="rej-head">
        <h2 class="rej-title">{{ title }}</h2>
      </div>
    </template>

    <p class="rej-sub">
      提交后这一轮判为打回，下面登记的每个问题都会变成一张待处理工单。
    </p>

    <div class="field-row field-row--first">
      <label class="field-label field-label--optional" for="reject-summary">打回摘要</label>
      <n-input
        :input-props="{ id: 'reject-summary' }"
        v-model:value="form.summary"
        placeholder="用一句话说清为什么打回"
        maxlength="200"
      />

      <p class="field-hint">一句话说清主要问题；选填，不填也能提交。</p>
    </div>

    <div class="field-row">
      <span class="field-label field-label--optional">打回原因分类</span>
      <n-select
        v-model:value="form.reason_category"
        :options="reasonCategoryOptions"
        aria-label="打回原因分类"
        placeholder="选一个或自己写，如：功能缺陷"
        filterable
        tag
        clearable
        class="rej-category-select"
      />
    </div>

      <!-- 每条问题作为一个 fieldset，错误就地显示（不弹 alert）

           排版从「一行塞五个控件」改成「有标签的网格」：
           原来一行里是 标题输入框 + 严重度 + 责任归属 + 负责人 + 删除按钮，
           三个下拉**没有标签**，用户看到「P2 · 一般 | 研发（代码/实现） |
           默认是这版的负责人」根本不知道哪个是哪个；而且输入框 min-width
           220px 会把整行挤到换行，一行变三行还看不出对应关系。

           现在：标题占一整行，三个下拉各带标签排一行，细节单独一行。
           每条问题之间用分隔线断开（原来只有一条 border-top）。 -->
      <fieldset
        v-for="(issue, i) in form.issues"
        :key="i"
        class="issue"
        :aria-invalid="errors[i] ? 'true' : undefined"
      >
        <legend class="sr-only">问题 {{ i + 1 }}</legend>

        <div class="issue-head">
          <label class="field-label field-label--required" :for="`issue-title-${i}`">
            问题 {{ i + 1 }}
          </label>
          <n-button
            v-if="form.issues.length > 1"
            quaternary
            size="small"
            class="issue-remove"
            @click="removeIssue(i)"
          >
            删掉这条
          </n-button>
        </div>

        <n-input
          :input-props="{ id: `issue-title-${i}`, 'aria-required': 'true', 'aria-invalid': errors[i] ? 'true' : undefined }"
          v-model:value="issue.title"
          placeholder="一句话说清是什么问题"
          class="issue-title"
          maxlength="200"
          @update:value="clearError(i)"
        />

        <div class="issue-grid">
          <div>
            <span class="field-label">严重度</span>
            <n-select
              v-model:value="issue.severity"
              :options="severityOptions"
              aria-label="有多严重"
              class="issue-cell"
            />
          </div>
          <div>
            <span class="field-label">责任归属</span>
            <n-select
              v-model:value="issue.responsibility"
              :options="responsibilityOptions"
              aria-label="问题出在谁身上"
              class="issue-cell"
            />
          </div>
          <div v-if="assigneeOptions.length">
            <span class="field-label field-label--optional">谁来做</span>
            <n-select
              v-model:value="issue.assignee_id"
              :options="assigneeOptions"
              placeholder="默认是这版的负责人"
              aria-label="谁来做"
              clearable
              class="issue-cell"
            />
          </div>
        </div>

        <!-- 问题详情（follow_up.detail）：复现步骤 / 补充说明，可选 -->
        <div class="issue-detail">
          <label class="field-label field-label--optional" :for="`issue-detail-${i}`">
            细节
          </label>
          <n-input
            :input-props="{ id: `issue-detail-${i}` }"
            v-model:value="issue.detail"
            type="textarea"
            placeholder="复现步骤、环境、期望结果"
            :autosize="{ minRows: 1, maxRows: 4 }"
          />
        </div>
        <div v-if="errors[i]" class="field-error" role="alert">{{ errors[i] }}</div>
      </fieldset>

      <!-- 屏幕阅读器播报汇总：提交失败时这里会读出来 -->
      <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

      <div class="rej-notify">
        本操作会通知：{{ notifyTargets }}
      </div>
    <template #footer>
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
    </template>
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
.rej-head { margin: 0; }
.rej-title {
  margin: 0;
  font-size: var(--pm-text-page);
  line-height: 1.4;
  font-weight: 600;
  color: var(--pm-ink);
}
.rej-sub {
  margin: 0;
  font-size: var(--pm-text-body);
  line-height: 1.5;
  color: var(--pm-ink-faint);
}
.rej-category-select { max-width: 18rem; }
.field-row--first { margin-top: var(--pm-gap-14); }

.issue {
  border: 0;
  border-top: 1px solid var(--pm-line);
  padding: var(--pm-gap-12) 0 0;
  margin: var(--pm-gap-14) 0 0;
}
.issue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-6);
}
.issue-head .field-label { margin-bottom: 0; }
.issue-remove { flex: none; }
.issue-title { width: 100%; }
.issue-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--pm-gap-10);
  margin-top: var(--pm-gap-10);
}
.issue-cell { width: 100%; }
.issue-detail { margin-top: var(--pm-gap-10); }

.rej-notify {
  margin-top: var(--pm-gap-14);
  padding: var(--pm-gap-8) var(--pm-gap-12);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  background: var(--pm-surface);
  font-size: var(--pm-text-caption);
  line-height: 1.5;
  color: var(--pm-ink-soft);
}
.rej-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
  width: 100%;
}
.rej-foot .field-actions { margin-top: 0; }

@media (max-width: 640px) {
  .issue-grid { grid-template-columns: 1fr; }
  .rej-foot { flex-direction: column-reverse; align-items: stretch; }
}
</style>
