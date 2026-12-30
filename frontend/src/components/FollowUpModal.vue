<template>
  <!-- 工单详情弹窗：字段 + 事件时间线 + 状态流转。
       项目详情页与全局快速跟进页共用这一份，避免两处读法不一致。
       字段区与时间线各拆成一个子组件（followup/ 下），这里只管
       「拉事件 / 流转状态 / 打开纠错链上的三个弹窗」这条主线。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    class="fu-modal"
    width="min(720px, 94vw)"
    @update:show="onUpdateShow"
  >
    <template #header>
      <div class="fu-modal-head">
        <span class="fu-id" :title="item?.id || ''">
          <span class="fu-glyph" aria-hidden="true">
            <Layers :size="14" />
          </span>
          <span class="tabular-nums">{{ shortId }}</span>
        </span>
        <span class="fu-status yz-pill" :class="`yz-pill--${item?.status || '待处理'}`">
          <span class="yz-dot" :class="`yz-dot--${item?.status || '待处理'}`" aria-hidden="true" />
          {{ item?.status || '—' }}
        </span>
      </div>
    </template>

    <!-- 标题本身就是 DialogTitle：Reka 的 DialogContent 靠 aria-labelledby 指到它，
         header 插槽里不给它就会指向一个不存在的 id（读屏拿不到弹窗名）。 -->
    <DialogTitle class="fu-title">{{ item?.title || '工单详情' }}</DialogTitle>

    <!-- 问题详情：打回时填的复现步骤 / 补充说明（可为空） -->
    <p v-if="item?.detail" class="fu-detail">{{ item.detail }}</p>

    <div v-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>{{ errorText(error) }}</span>
      <YzButton size="sm" @click="load">重试</YzButton>
    </div>

    <FollowUpFields
      :item="item"
      :project-name="projectName"
      :due-ts="dueTs"
      :saving-due="savingDue"
      :overdue-now="overdueNow"
      :priority-differs="priorityDiffers"
      @save-due="saveDue"
    />

    <FollowUpTimeline :events="events" :loading="eventsLoading" />

    <template #footer>
      <div class="fu-foot">
        <div class="fu-foot-note">
          <!-- 状态机到终态后没有下一步操作；非终态的下一步已由右侧动作按钮直接表达 -->
          <span v-if="!actions.length" class="fu-muted">
            {{ terminalNote(props.item?.status) }}
          </span>
        </div>
        <div class="fu-foot-actions">
          <!-- 修改记录（纠错）：原记录不覆盖（服务端写 supersedes 链），修改原因必填。 -->
          <YzButton v-if="canCorrect" :disabled="busy" @click="openCorrect">
            修改记录
          </YzButton>
          <YzButton
            v-if="canCorrect && rejectionTarget"
            :disabled="busy"
            @click="openCorrectRejection"
          >
            修改打回时间
          </YzButton>
          <YzButton
            v-for="a in actions"
            :key="a.key"
            :variant="a.tone === 'primary' ? 'primary' : 'secondary'"
            :loading="busy && !isRejectAction(a)"
            :disabled="busy"
            @click="onAction(a)"
          >
            {{ a.label }}
          </YzButton>
          <YzButton :disabled="busy" @click="close">关闭</YzButton>
        </div>
      </div>
    </template>

    <CorrectFollowUpModal
      v-model:show="correctOpen"
      :target="item"
      @corrected="onCorrected"
    />
    <CorrectRejectionTimeModal
      v-model:show="correctRejectionOpen"
      :target="rejectionTarget"
      @corrected="onCorrected"
    />
    <RejectFollowUpModal
      v-model:show="rejectOpen"
      :target="item"
      @rejected="onRejected"
    />
  </YzModal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { DialogTitle } from 'reka-ui'
import { Layers } from '@lucide/vue'
import api from '../api/index.js'
import { errorText, notify, confirm } from '../feedback.js'
import { currentUser } from '../auth.js'
import { formatDateTime } from '../utils/format.js'
import { actionsFor, isRejectAction, runTransition, terminalNote } from '../followUpState.js'
import { eventPayload } from './followup/eventView.js'
import FollowUpFields from './followup/FollowUpFields.vue'
import FollowUpTimeline from './followup/FollowUpTimeline.vue'
import CorrectFollowUpModal from './CorrectFollowUpModal.vue'
import CorrectRejectionTimeModal from './CorrectRejectionTimeModal.vue'
import RejectFollowUpModal from './RejectFollowUpModal.vue'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 工单对象；不传时只显示空壳 */
  item: { type: Object, default: null },
  /** 项目名（列表接口只给 project_id，这里补一个人类可读的名字） */
  projectName: { type: String, default: '' },
})
// switch-item：纠错后旧行作废，父级（看板）据此把详情切到新有效行；
// 不声明在 emits 里，Vue 不会把监听当作组件事件转发（实测切行不生效）
const emit = defineEmits(['update:show', 'changed', 'switch-item'])

const events = ref([])
const eventsLoading = ref(false)
const error = ref(null)
const busy = ref(false)
const savingDue = ref(false)
const correctOpen = ref(false)
const correctRejectionOpen = ref(false)
const rejectOpen = ref(false)

/** 改记录与改打回时间是管理员动作（role='admin' 或 users.is_admin，
 *  与人员 / 空间同一道判据；后端 perm.can_correct_responsibility /
 *  can_correct_timestamps 同样用 is_admin，不会前端看得到后端 403） */
const superseded = computed(() =>
  events.value.some((ev) => String(ev.payload || '').includes('supersedes') || eventPayload(ev)?.supersedes)
)
const canCorrect = computed(() => {
  const u = currentUser.value
  return (Boolean(u?.is_admin) || u?.role === 'admin') && !superseded.value
})

/** 改打回时间要的是 rejections 表上的那一行；字段都在工单 payload 里 */
const rejectionTarget = computed(() => {
  const it = props.item
  if (!it?.rejection_id) return null
  return {
    id: it.rejection_id,
    round_no: it.round_no,
    project_name: props.projectName || it.project_name || '',
    rejected_at: it.rejected_at,
  }
})

function openCorrect() {
  correctOpen.value = true
}

function openCorrectRejection() {
  if (!rejectionTarget.value) return
  correctRejectionOpen.value = true
}

/** 改完了：切到纠错后的新有效行，重拉时间线并通知父级刷新列表 */
function onCorrected(res) {
  load()
  const nextId = res?.follow_up_id || res?.superseded_by
  if (nextId && nextId !== props.item?.id) {
    // 只发 switch-item：父级 onSwitchItem 自己会 await reload()。
    // 若再 emit('changed')，父级会立即再发一次 reload，把 await 中的那次
    // 判成过期请求提前返回 → 列表还是旧的，找不到新行 id，弹窗停在旧行。
    emit('switch-item', nextId)
    return
  }
  emit('changed')
}

/** 截止日期在日期选择器里是毫秒时间戳；没有就是 null */
const dueTs = computed(() => {
  const raw = props.item?.due_at
  if (!raw) return null
  const t = new Date(raw).getTime()
  return Number.isNaN(t) ? null : t
})

/** 未关闭且已过截止日期 —— 与度量页「已逾期」同一个判据 */
const overdueNow = computed(() => {
  if (!dueTs.value || props.item?.status === '已关闭') return false
  return dueTs.value < Date.now()
})

/** 今天 0 点（本地时区），用来判断选的日期是不是过去的日子 */
function startOfTodayTs() {
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
}

async function saveDue(ts) {
  if (!props.item?.id || savingDue.value) return
  if (ts != null && ts < startOfTodayTs()) {
    const label = formatDateTime(new Date(ts).toISOString()).slice(0, 10)
    const ok = await confirm({
      title: '截止日期选在了过去',
      content: `你选的是 ${label}，早于今天。设成过去的日期后这张工单会立刻算「已逾期」，确定吗？`,
      positiveText: '确定设过去日期',
      negativeText: '重新选',
      type: 'warning',
    })
    if (!ok) return
  }
  savingDue.value = true
  try {
    // 统一存当天本地 23:59:59 对应的 UTC 时间：截止日是「这一天过完才算逾期」，
    // 而不是存 00:00 UTC（北京时间当天早上 08:00 就逾期，整天的活都变逾期）。
    const d = new Date(ts)
    const endOfDayLocal = new Date(d.getFullYear(), d.getMonth(), d.getDate(), 23, 59, 59)
    const iso = ts == null ? null : endOfDayLocal.toISOString()
    await api.setFollowUpDue(props.item.id, iso)
    notify.success(iso ? `截止日期已设为 ${formatDateTime(iso).slice(0, 10)}` : '截止日期已清掉')
    emit('changed')
  } catch (e) {
    notify.error(e)
  } finally {
    savingDue.value = false
  }
}

/** 当前工单能做的动作（与表格、看板共用 actionsFor，三处语义一致） */
const actions = computed(() => actionsFor(props.item).primary)

/** 弹窗顶部显示业务短码而不是整串 UUID（完整 id 留在 title 里） */
const shortId = computed(() => {
  const code = String(props.item?.code || '').trim()
  if (code) return code
  const id = String(props.item?.id || '')
  return id ? id.slice(0, 8) : '—'
})

/**
 * 优先级与严重度不一致时才单独列出优先级。
 * priority 平时是 severity 的副本（新建工单、验收打回都写同一个值），
 * 两列并排会让人以为数据打架；真不一致时那才是需要被看见的事实。
 */
const priorityDiffers = computed(() => {
  const sev = String(props.item?.severity || '').trim()
  const pri = String(props.item?.priority || '').trim()
  return Boolean(sev && pri && sev !== pri)
})

async function load() {
  if (!props.item?.id) {
    events.value = []
    return
  }
  eventsLoading.value = true
  error.value = null
  try {
    events.value = await api.followUpEvents(props.item.id)
  } catch (e) {
    error.value = e
    events.value = []
  } finally {
    eventsLoading.value = false
  }
}

// 打开时拉事件；同一张工单重复打开不重复拉（除非上一轮失败）
watch(
  () => props.show,
  (open) => {
    if (open) load()
  }
)

// 弹窗开着时切换到另一张工单（item 变化）也要重拉时间线：
// 只 watch show 的话，换单后时间线还停在上一张工单的处理记录上。
watch(
  () => props.item?.id,
  (id, oldId) => {
    if (props.show && id && id !== oldId) load()
  }
)

async function act(target) {
  if (busy.value || !props.item?.id) return
  busy.value = true
  try {
    await runTransition(props.item.status, target, api, props.item.id)
    notify.success(`已更新为「${target}」`)
    // 动作成功后刷新时间线：否则弹窗里状态变了、事件列表还是旧的一份
    await load()
    // 把新状态带出去，父级据此同步 currentItem（避免弹窗停留在旧状态/旧按钮）
    emit('changed', target)
  } catch (e) {
    // 服务端拒绝（非法转移 / 越权）：弹窗不关，把原因告诉用户
    notify.error(e)
  } finally {
    busy.value = false
  }
}

/** 打回（不通过）不直接执行：要写原因、要提醒重开次数 +1，走确认弹窗 */
function onAction(a) {
  if (isRejectAction(a)) {
    rejectOpen.value = true
    return
  }
  act(a.target)
}

/** 打回成功：刷新时间线并通知父级刷新列表 */
async function onRejected() {
  await load()
  emit('changed')
}

function close() {
  emit('update:show', false)
}

function onUpdateShow(v) {
  if (!v) close()
}
</script>

<style scoped>
/* 弹窗头：短码在左、状态药丸在右，右边给关闭按钮留位置 */
.fu-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding-right: 1.25rem;
}

/* 编号：短码 + 图标，不再把整串 UUID 摊在标题上面 */
.fu-id {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  line-height: 14px;
  font-weight: 500;
  color: var(--yz-ink-ghost);
}

.fu-glyph {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
}

/* 标题 */
.fu-title {
  margin: 0 0 0.875rem;
  font-size: 1.25rem;
  line-height: 1.35;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--yz-ink);
  word-break: break-word;
}

/* 问题详情：浅底说明块，保留换行 */
.fu-detail {
  margin: 0 0 1rem;
  padding: 0.75rem 0.875rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  background: var(--yz-panel);
  font-size: var(--yz-text-body);
  line-height: 1.6;
  color: var(--yz-ink-soft);
  white-space: pre-line;
  word-break: break-word;
}

.fu-muted {
  font-size: var(--yz-text-caption);
  line-height: 20px;
  color: var(--yz-ink-ghost);
  margin: 0;
}

/* 底部：说明在左，操作在右 */
.fu-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  width: 100%;
}
.fu-foot-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.fu-foot-note {
  min-width: 0;
}

@media (max-width: 560px) {
  .fu-foot {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
