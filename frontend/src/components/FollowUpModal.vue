<template>
  <!-- 工单详情弹窗：字段 + 事件时间线 + 状态流转。
       项目详情页与全局快速跟进页共用这一份，避免两处读法不一致。
       样式取自 taste/plane 画布：纸白底、墨色四级、唯一强调色 #006b9e、
       控件 28px、圆角 6/8、发丝线 1px。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    preset="card"
    :bordered="false"
    class="fu-modal pm-modal"
    :style="{ width: 'min(720px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <template #header>
      <div class="fu-modal-head">
        <span class="fu-id" :title="item?.id || ''">
          <span class="fu-glyph" aria-hidden="true">
            <svg viewBox="0 0 16 16" width="14" height="14">
              <path d="M8 1.6 14 4.8v6.4L8 14.4 2 11.2V4.8z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round" />
              <path d="M2 4.8 8 8l6-3.2M8 8v6.4" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round" />
            </svg>
          </span>
          <span class="tabular-nums">{{ shortId }}</span>
        </span>
        <span class="fu-status pm-status-pill" :class="`pm-status-pill--${item?.status || '待处理'}`">
          <span class="pm-dot" :class="`pm-dot--${item?.status || '待处理'}`" aria-hidden="true" />
          {{ item?.status || '—' }}
        </span>
      </div>
    </template>
    <h2 class="fu-title">{{ item?.title || '工单详情' }}</h2>

    <!-- 问题详情：打回时填的复现步骤 / 补充说明（可为空） -->
    <p v-if="item?.detail" class="fu-detail">{{ item.detail }}</p>

    <div v-if="error" class="fu-error" role="alert">
      <span>{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!-- 字段区：两列，标签在上 -->
    <dl class="fu-fields">
      <div class="fu-field">
        <dt>来源</dt>
        <dd>{{ item?.source || '—' }}</dd>
      </div>
      <div class="fu-field">
        <dt>严重度</dt>
        <dd>
          <span
            class="prio-badge"
            :class="`pm-prio--${item?.severity || 'P3'}`"
            :title="severityHint(item?.severity)"
          >
            {{ item?.severity || '—' }}
          </span>
        </dd>
      </div>
      <div class="fu-field">
        <dt>责任归属</dt>
        <dd>{{ item?.responsibility || '—' }}</dd>
      </div>
      <div class="fu-field">
        <dt>负责人</dt>
        <dd>{{ item?.assignee_name || '未指派' }}</dd>
      </div>
      <div class="fu-field">
        <dt>所属项目</dt>
        <dd>{{ projectName || item?.project_name || item?.project_id || '—' }}</dd>
      </div>
      <!-- 所属需求：卡片是需求下的任务，关联到需求（requirement_id） -->
      <div class="fu-field">
        <dt>所属需求</dt>
        <dd>
          <router-link
            v-if="item?.requirement_id"
            class="fu-link"
            :to="{ path: `/projects/${item.project_id}`, query: { tab: 'requirements' } }"
            :title="item.requirement_title || '看所属需求'"
          >
            {{ item.requirement_title || '需求' }}
          </router-link>
          <span v-else>未关联需求</span>
        </dd>
      </div>
      <div class="fu-field">
        <dt>需求文档</dt>
        <dd>
          <a
            v-if="item?.doc_title"
            class="fu-link"
            :href="item.doc_url || '#'"
            :target="item.doc_url && !item.doc_url.startsWith('/') ? '_blank' : undefined"
            rel="noopener"
          >
            {{ item.doc_title }}
          </a>
          <span v-else>未关联</span>
        </dd>
      </div>
      <div class="fu-field">
        <dt>哪一轮验收打的</dt>
        <dd>
          <router-link
            v-if="item?.round_no && item?.project_id"
            class="fu-link"
            :to="{ path: `/projects/${item.project_id}`, query: { tab: 'rounds' } }"
            :title="item.rejected_at ? `打回时间 ${formatDateTime(item.rejected_at)}` : '查看验收轮次'"
          >
            第 {{ item.round_no }} 轮
          </router-link>
          <span v-else>—</span>
        </dd>
      </div>
      <div class="fu-field">
        <dt>创建时间</dt>
        <dd class="tabular-nums">{{ formatDateTime(item?.created_at) || '—' }}</dd>
      </div>
      <!-- 截止日期：度量页的「未来 1 天内到期 / 已逾期」就数它。
           可空 —— 没定就是不进那两个数，不硬编一个假日期。 -->
      <div class="fu-field">
        <dt>截止日期</dt>
        <dd class="fu-due">
          <n-date-picker
            size="small"
            type="date"
            :value="dueTs"
            :loading="savingDue"
            :disabled="!item?.id"
            clearable
            placeholder="未定"
            aria-label="截止日期"
            @update:value="saveDue"
          />
          <span v-if="overdueNow" class="fu-due-overdue">已逾期</span>
        </dd>
      </div>
      <!-- 优先级只在真的与严重度不同时才出现：
           priority 是 severity 的副本（新建工单、验收打回都写同一个值），
           两个字段并排显示会让用户以为数据打架。历史数据里真有过 P1/P2
           不一致的情况（旧种子行），那时才值得单独指出来。 -->
      <div v-if="priorityDiffers" class="fu-field">
        <dt>优先级（与严重度不同）</dt>
        <dd>
          <span class="prio-badge" :class="`pm-prio--${item?.priority || 'P3'}`">
            {{ item?.priority || '—' }}
          </span>
        </dd>
      </div>
      <div class="fu-field">
        <dt>被退回过几次</dt>
        <dd class="tabular-nums">{{ item?.reopen_count ?? 0 }}</dd>
      </div>
    </dl>

    <!-- 处理记录：跨纠错链，服务端已按链返回 -->
    <section class="fu-timeline" aria-labelledby="fu-timeline-title">
      <h3 id="fu-timeline-title" class="fu-section-title">处理记录</h3>
      <p v-if="eventsLoading" class="fu-muted">加载中…</p>
      <p v-else-if="!events.length" class="fu-muted">暂无处理记录</p>
      <ol v-else class="fu-events">
        <li v-for="ev in displayEvents" :key="ev.id" class="fu-event">
          <span
            class="fu-event-dot"
            :class="{
              'fu-event-dot--danger': ev.type === '复验不通过',
              'fu-event-dot--pending': ev.type === '纠错' || ev.type === '撤销',
            }"
            aria-hidden="true"
          />
          <span class="fu-event-main">
            <span class="fu-event-line">
              <span class="fu-event-text">{{ ev.view.title }}</span>
            </span>
            <p v-if="ev.view.detail" class="fu-event-detail">{{ ev.view.detail }}</p>
            <span class="fu-event-meta">
              <span v-if="ev.actor_name">{{ ev.actor_name }}</span>
              <span class="tabular-nums">{{ formatDateTime(ev.at) }}</span>
            </span>
          </span>
        </li>
      </ol>
    </section>

    <template #footer>
    <div class="fu-foot">
      <div class="fu-foot-note">
        <!-- 状态机到终态后没有下一步操作；非终态的下一步已由右侧动作按钮直接表达 -->
        <span v-if="!actions.length" class="fu-muted">
          {{ terminalNote(props.item?.status) }}
        </span>
      </div>
      <n-space>
        <!-- 修改记录（纠错）：原记录不覆盖（服务端写 supersedes 链），修改原因必填。 -->
        <n-button v-if="canCorrect" :disabled="busy" @click="openCorrect">
          修改记录
        </n-button>
        <n-button
          v-if="canCorrect && rejectionTarget"
          :disabled="busy"
          @click="openCorrectRejection"
        >
          修改打回时间
        </n-button>
        <n-button
          v-for="a in actions"
          :key="a.key"
          :type="a.tone === 'primary' ? 'primary' : 'default'"
          :loading="busy && !isRejectAction(a)"
          :disabled="busy"
          @click="onAction(a)"
        >
          {{ a.label }}
        </n-button>
        <n-button :disabled="busy" @click="close">关闭</n-button>
      </n-space>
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
  </n-modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify, confirm } from '../feedback.js'
import { currentUser } from '../auth.js'
import { formatDateTime } from '../utils/format.js'
import { severityHint } from '../terms.js'
import { actionsFor, isRejectAction, runTransition, terminalNote } from '../followUpState.js'
import CorrectFollowUpModal from './CorrectFollowUpModal.vue'
import CorrectRejectionTimeModal from './CorrectRejectionTimeModal.vue'
import RejectFollowUpModal from './RejectFollowUpModal.vue'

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

/** 解析事件 payload（JSON 文本），拿不到就返回 null。 */
function eventPayload(ev) {
  if (!ev?.payload) return null
  if (typeof ev.payload === 'object') return ev.payload
  try {
    const v = JSON.parse(ev.payload)
    return v && typeof v === 'object' ? v : null
  } catch {
    return null
  }
}

const EVENT_FIELD_LABELS = {
  responsibility: '责任归属',
  severity: '严重度',
  resolved_at: '修复时间',
  verified_at: '验收通过时间',
  origin_assignment_id: '来源接手',
}

/** 修改记录里每个字段的新值展示成人话 */
function eventFieldValue(key, value) {
  if (key === 'origin_assignment_id') return '已更新'
  if (key === 'resolved_at' || key === 'verified_at') {
    return value ? formatDateTime(value) : '未填写'
  }
  return `「${value ?? '—'}」`
}

/**
 * 一条事件 → 一句看得懂的话。
 * 服务端的 type 是内部叫法（状态转移 / 纠错等），这里翻成用户读得懂的动作，
 * 并把 payload 里的字段变化、原因展开；拿不到细节时退回类型名，不编造。
 */
function eventView(ev) {
  const p = eventPayload(ev) || {}
  const type = ev?.type || ''

  if (type === '状态转移') {
    if (!p.from && p.to) {
      return {
        title: '新建工单',
        detail: p.to !== '待处理' ? `初始状态：${p.to}` : '',
      }
    }
    if (p.from && p.to) {
      return { title: `状态从「${p.from}」改为「${p.to}」`, detail: '' }
    }
    return { title: '状态变更', detail: '' }
  }

  if (type === '复验不通过') {
    const to = p.to ? `，退回「${p.to}」` : ''
    return {
      title: `复验不通过${to}`,
      detail: p.reason ? `原因：${p.reason}` : '',
    }
  }

  if (type === '撤销') {
    const move = p.from && p.to ? `：从「${p.from}」退回「${p.to}」` : ''
    const who = p.undone_actor ? `撤销了 ${p.undone_actor} 的操作` : ''
    const why = p.reason ? `原因：${p.reason}` : ''
    return {
      title: `撤销${move}`,
      detail: [who, why].filter(Boolean).join('；'),
    }
  }

  if (type === '纠错') {
    const fields = p.corrected_fields && typeof p.corrected_fields === 'object'
      ? Object.entries(p.corrected_fields).map(
          ([key, value]) =>
            `${EVENT_FIELD_LABELS[key] || key}改为${eventFieldValue(key, value)}`
        )
      : []
    return {
      title: fields.length ? `修改记录：${fields.join('，')}` : '修改记录',
      detail: p.reason ? `原因：${p.reason}` : '',
    }
  }

  return {
    title: type || '事件',
    detail: typeof p.reason === 'string' ? `原因：${p.reason}` : '',
  }
}

const displayEvents = computed(() =>
  events.value.map((ev) => ({ ...ev, view: eventView(ev) }))
)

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

async function act(target) {  if (busy.value || !props.item?.id) return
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
/* 弹窗本体：白底、8px 圆角（pm-modal 统一皮肤） */
.fu-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-12);
  padding-right: var(--pm-gap-20);
}

/* 编号：短码 + 图标，不再把整串 UUID 摊在标题上面 */
.fu-id {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-8);
  font-family: var(--pm-font-mono);
  font-size: var(--pm-text-caption);
  line-height: 14px;
  font-weight: 500;
  color: var(--pm-ink-ghost);
}

.fu-glyph {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  background: var(--pm-accent-subtle);
  color: var(--pm-accent-on-tint);
}

/* 状态药丸 */


/* 标题 */
.fu-title {
  margin: 0 0 var(--pm-gap-14);
  font-size: 1.25rem;
  line-height: 1.35;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--pm-ink);
  word-break: break-word;
}

/* 问题详情：浅底说明块，保留换行 */
.fu-detail {
  margin: 0 0 var(--pm-gap-16);
  padding: var(--pm-gap-12) var(--pm-gap-14);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  background: var(--pm-surface);
  font-size: var(--pm-text-body);
  line-height: 1.6;
  color: var(--pm-ink-soft);
  white-space: pre-line;
  word-break: break-word;
}

/* 字段区：三列属性面板 */
.fu-due {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: var(--pm-gap-8);
  min-width: 0;
}
.fu-due .n-date-picker {
  flex: 1 1 auto;
  min-width: 0;
}
.fu-due-overdue {
  flex: none;
  white-space: nowrap;
  font-size: var(--pm-text-caption);
  color: var(--pm-danger-strong);
  font-weight: 600;
}
.fu-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--pm-gap-14) var(--pm-gap-20);
  margin: 0 0 var(--pm-gap-20);
  padding: var(--pm-gap-14) var(--pm-gap-16);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  background: var(--pm-surface);
}

.fu-field {
  min-width: 0;
}

.fu-field dt {
  font-size: var(--pm-text-micro);
  font-weight: 500;
  line-height: 14px;
  letter-spacing: 0.03em;
  color: var(--pm-ink-ghost);
  margin-bottom: var(--pm-gap-4);
}

.fu-field dd {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--pm-gap-6);
  font-size: var(--pm-text-body);
  line-height: 1.5;
  font-weight: 500;
  color: var(--pm-ink);
  word-break: break-word;
}
.fu-link {
  color: var(--pm-accent);
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.fu-link:hover {
  color: var(--pm-accent-hover);
}
.fu-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 2px;
}

/* 时间线 */
.fu-section-title {
  margin: 0 0 var(--pm-gap-10);
  font-size: var(--pm-text-body);
  line-height: 20px;
  font-weight: 600;
  color: var(--pm-ink);
}

.fu-events {
  list-style: none;
  margin: 0;
  padding: 0;
  border-top: 1px solid var(--pm-line);
}

.fu-event {
  display: flex;
  align-items: flex-start;
  gap: var(--pm-gap-10);
  padding: 10px 2px;
  border-bottom: 1px solid var(--pm-line);
  font-size: var(--pm-text-body);
  line-height: 20px;
}

.fu-event-dot {
  width: 7px;
  height: 7px;
  margin-top: 6px;
  border-radius: 50%;
  background: var(--pm-accent);
  flex: none;
}
.fu-event-dot--danger {
  background: var(--pm-state-danger);
}
.fu-event-dot--pending {
  background: var(--pm-state-pending);
}

.fu-event-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.fu-event-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
  min-width: 0;
}

.fu-event-text {
  font-weight: 500;
  color: var(--pm-ink);
  word-break: break-word;
}

.fu-event-detail {
  margin: 0;
  font-size: var(--pm-text-caption);
  line-height: 1.5;
  color: var(--pm-ink-soft);
  word-break: break-word;
}

.fu-event-meta {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  line-height: 1.5;
}

.fu-event-at {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  flex: none;
}

.fu-event-payload {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-faint);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.prio-badge {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: var(--pm-text-micro);
  font-weight: 600;
  line-height: 1;
}

.fu-muted {
  font-size: var(--pm-text-caption);
  line-height: 20px;
  color: var(--pm-ink-ghost);
  margin: 0;
}

/* 错误条：就地把原因说清，不关弹窗 */
.fu-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-12);
  padding: var(--pm-gap-10) var(--pm-gap-12);
  margin-bottom: var(--pm-gap-16);
  border: 1px solid var(--pm-tag-error-border);
  border-radius: var(--pm-radius-lg);
  background: var(--pm-tag-error-bg);
  font-size: var(--pm-text-body);
  color: var(--pm-tag-error-fg);
}

/* 底部：说明在左，操作在右 */
.fu-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
}
.fu-foot :deep(.n-space) {
  flex-wrap: wrap;
  row-gap: var(--pm-gap-8);
}

.fu-foot-note {
  min-width: 0;
}

@media (max-width: 640px) {
  .fu-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .fu-fields {
    grid-template-columns: minmax(0, 1fr);
  }

  .fu-foot {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
