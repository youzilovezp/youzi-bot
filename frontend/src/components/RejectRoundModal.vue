<template>
  <!-- 判打回：原子表单（一轮一结论 + n 条问题，每条带责任归属与严重度）
       验收页与项目详情页共用这一份，避免两处表单行为不一致。
       草稿存 sessionStorage：误点遮罩/误关标签页回来还能接着填。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    class="rej-modal"
    width="min(680px, 94vw)"
    initial-focus="#reject-summary"
    @update:show="onUpdateShow"
  >
    <template #header>
      <div class="rej-head">
        <!-- 可见标题直接就是 DialogTitle：Reka 的 DialogContent 靠 aria-labelledby
             指到它，header 插槽里不给它就会指向一个不存在的 id。 -->
        <DialogTitle class="rej-title">{{ title }}</DialogTitle>
      </div>
    </template>

    <p class="rej-sub">
      打回后，下面每个问题会生成一张待处理工单。
    </p>

    <div class="yz-field-row rej-row-first">
      <label class="yz-field-label" for="reject-summary">打回摘要</label>
      <YzInput
        id="reject-summary"
        v-model="form.summary"
        placeholder="用一句话说清为什么打回"
        :maxlength="200"
      />
      <p class="yz-field-hint">一句话说清主要问题；选填，不填也能提交。</p>
    </div>

    <div class="yz-field-row">
      <span class="yz-field-label">打回原因分类</span>
      <!-- 常用项走下拉；后端只限 64 字、无枚举（docs/11 的示例是「功能缺陷 / 环境问题」），
           只给下拉会把人卡在没覆盖的选项上，所以留一个「自己写」出口。 -->
      <div v-if="!categoryFree" class="rej-category-select">
        <YzSelect
          v-model="form.reason_category"
          :options="reasonCategoryOptions"
          aria-label="打回原因分类"
          placeholder="选一个或自己写，如：功能缺陷"
          filterable
          clearable
        />
      </div>
      <YzInput
        v-else
        v-model="form.reason_category"
        placeholder="自己写一个分类，如：功能缺陷"
        :maxlength="64"
        aria-label="打回原因分类"
      />
      <button type="button" class="rej-category-toggle" @click="toggleCategoryFree">
        {{ categoryFree ? '从常用项里选' : '自己写一个' }}
      </button>
    </div>

    <!-- 每条问题作为一个 fieldset，错误就地显示（不弹 alert）。
         每条之间用分隔线断开（原来只有一条 border-top）。 -->
    <RejectIssueFieldset
      v-for="(issue, i) in form.issues"
      :key="i"
      :issue="issue"
      :index="i"
      :error="errors[i] || ''"
      :removable="form.issues.length > 1"
      :severity-options="severityOptions"
      :responsibility-options="responsibilityOptions"
      :assignee-options="assigneeOptions"
      @remove="removeIssue"
      @clear-error="clearError"
    />

    <!-- 屏幕阅读器播报汇总：提交失败时这里会读出来 -->
    <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

    <div class="rej-notify">
      本操作会通知：{{ notifyTargets }}
    </div>

    <template #footer>
      <div class="rej-foot">
        <YzButton :disabled="submitting" @click="addIssue">+ 加一条问题</YzButton>
        <div class="yz-field-actions rej-foot-actions">
          <YzButton :disabled="submitting" @click="requestClose">取消</YzButton>
          <YzButton
            variant="primary"
            :loading="submitting"
            :disabled="submitting"
            @click="submit"
          >
            打回并生成工单
          </YzButton>
        </div>
      </div>
    </template>
  </YzModal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { DialogTitle } from 'reka-ui'
import api from '../api/index.js'
import { confirm, notify } from '../feedback.js'
import RejectIssueFieldset from './followup/RejectIssueFieldset.vue'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'
import YzSelect from './ui/YzSelect.vue'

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
// 给几个常用项 + 「自己写」出口 —— 不会把人卡在没覆盖的选项上。
const reasonCategoryOptions = ['功能缺陷', '环境问题', '需求问题', '体验问题'].map((v) => ({
  label: v,
  value: v,
}))
const PRESET_CATEGORIES = reasonCategoryOptions.map((o) => o.value)

/** 分类是否走「自己写」输入框（草稿里存了非常用项时也走这条） */
const categoryFree = ref(false)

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

/**
 * 在「常用项下拉」与「自己写」之间切换。
 * 回到下拉时丢掉非常用值：下拉显示不出它，留着只会让用户以为选中了别的项。
 */
function toggleCategoryFree() {
  if (categoryFree.value) {
    categoryFree.value = false
    if (form.reason_category && !PRESET_CATEGORIES.includes(form.reason_category)) {
      form.reason_category = null
    }
    return
  }
  categoryFree.value = true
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
    categoryFree.value = false
    const raw = sessionStorage.getItem(draftKey())
    if (raw) {
      try {
        const d = JSON.parse(raw)
        form.summary = d.summary || ''
        form.reason_category = d.reason_category || null
        // 旧草稿没有 detail 字段：逐条补默认值，别让输入框拿到 undefined
        form.issues = d.issues?.length
          ? d.issues.map((x) => ({ ...emptyIssue(), ...x }))
          : [emptyIssue()]
        categoryFree.value =
          Boolean(form.reason_category) && !PRESET_CATEGORIES.includes(form.reason_category)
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
  font-size: var(--yz-text-page);
  line-height: 1.4;
  font-weight: 600;
  color: var(--yz-ink);
}
.rej-sub {
  margin: 0;
  font-size: var(--yz-text-body);
  line-height: 1.5;
  color: var(--yz-ink-faint);
}
.rej-row-first { margin-top: 0.875rem; }
/* 宽度挂在包裹层：YzSelect 的根是 Reka 的 Root（不渲染 DOM），class 落不到触发器上 */
.rej-category-select { max-width: 18rem; }
.rej-category-toggle {
  align-self: flex-start;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--yz-accent);
  font-size: var(--yz-text-caption);
  line-height: 1.5;
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.rej-category-toggle:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: 2px;
}

.rej-notify {
  margin-top: 0.875rem;
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-control);
  background: var(--yz-panel);
  font-size: var(--yz-text-caption);
  line-height: 1.5;
  color: var(--yz-ink-soft);
}
.rej-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  width: 100%;
}
.rej-foot-actions { margin-top: 0; }

@media (max-width: 640px) {
  .rej-foot { flex-direction: column-reverse; align-items: stretch; }
}
</style>
