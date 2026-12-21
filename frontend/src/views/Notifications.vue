<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">通知</h2>
        <p class="pm-page-sub">决定哪些事要通知你，下面是发送记录。</p>
      </div>
    </header>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <!-- 订阅 -->
    <div class="pm-card sub-card">
      <div class="pm-card-head">
        <div class="sub-card-head">
          <div class="sub-head-left">
            <h3 class="pm-card-title">我的订阅</h3>
            <span class="sub-stats" aria-label="订阅状态统计">
              <span>只发给我 <b class="tabular-nums">{{ subStats.subscribed }}</b></span>
              <span>按角色发 <b class="tabular-nums">{{ subStats.defaults }}</b></span>
              <span>不发给我 <b class="tabular-nums">{{ subStats.unsubscribed }}</b></span>
            </span>
          </div>
          <span class="note sub-legend">
            每一件事选一种：只发给我 / 按角色发 / 不发给我
          </span>
        </div>
      </div>
      <div v-if="subsError" class="retry-bar" role="alert">
        <span>订阅加载失败：{{ errorText(subsError) }}</span>
        <n-button size="small" @click="loadSubs">重试</n-button>
      </div>

      <n-spin :show="subsLoading" :delay="SPIN_DELAY_MS">
        <div class="sub-list">
          <div
            v-for="e in events"
            :key="e.key"
            class="sub-row"
            :class="{ 'sub-row--on': stateOf(e.key) === 'subscribed' }"
            :aria-invalid="subsError ? 'true' : undefined"
          >
            <div class="sub-text">
              <div class="sub-title">
                <span class="sub-label">{{ e.label }}</span>
              </div>
              <div class="note sub-desc">{{ e.description }}</div>
              <!-- 三态按钮组：不用复选框。
                   复选框的「半选」是界面里最难懂的状态 —— 用户得先读图例才知道
                   半选是什么意思，而且点两次才能看出区别。
                   改成三个并列的按钮，每个按钮**写清自己的意思**：
                   只发给我 / 按角色发 / 不发给我。选哪个就是哪个，不用推理。 -->
              <div class="sub-choice" role="group" :aria-label="`${e.label} 怎么通知`">
                <button
                  type="button"
                  class="sub-choice-btn"
                  :class="{ 'sub-choice-btn--on': stateOf(e.key) === 'subscribed' }"
                  :aria-pressed="stateOf(e.key) === 'subscribed'"
                  @click="toggle(e.key, true)"
                >
                  只发给我
                </button>
                <button
                  type="button"
                  class="sub-choice-btn"
                  :class="{ 'sub-choice-btn--on': stateOf(e.key) === null }"
                  :aria-pressed="stateOf(e.key) === null"
                  @click="setDefault(e.key)"
                >
                  按角色发{{ defaultRoleText(e) ? `（${defaultRoleText(e)}）` : '' }}
                </button>
                <button
                  type="button"
                  class="sub-choice-btn"
                  :class="{ 'sub-choice-btn--on': stateOf(e.key) === 'unsubscribed' }"
                  :aria-pressed="stateOf(e.key) === 'unsubscribed'"
                  @click="toggle(e.key, false)"
                >
                  不发给我
                </button>
              </div>
            </div>
          </div>
        </div>
      </n-spin>

      <div class="note sub-foot">
        退订只影响你自己，不会改别人的通知。
      </div>
    </div>

    <!-- 发送记录 -->
    <div class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">发送记录</h3>
        <div class="pm-toolbar outbox-toolbar">
          <!-- 按事件筛：后端一直支持 event_type 参数，界面上没给入口。
               发送记录多了以后，「哪类通知没发出去」只能靠肉眼扫事件列 ——
               有了这个下拉，一眼就能只盯某一类（比如只看失败的「提交复验」）。 -->
          <n-select
            v-model:value="eventTypeFilter"
            :options="eventTypeOptions"
            aria-label="按事件筛选"
            clearable
            placeholder="全部事件"
            style="width: 170px"
            @update:value="loadOutbox"
          />
          <n-select
            v-model:value="statusFilter"
            :options="statusOptions"
            aria-label="按状态筛选"
            clearable
            placeholder="全部状态"
            style="width: 130px"
            @update:value="loadOutbox"
          />
          <n-button :loading="outboxLoading" @click="loadOutbox">刷新</n-button>
        </div>
      </div>

      <div class="table-panel outbox-panel">
      <vxe-table
        ref="outboxTable"
        class="outbox-table"
        show-overflow="title"
        :data="outbox"
        :height="outboxHeight"
        :empty-text="outboxEmpty"
      >
        <vxe-column field="event_type" title="事件" width="110">
          <template #default="{ row }">
            <span class="outbox-event">{{ row.event_label || row.event_type }}</span>
          </template>
        </vxe-column>
        <vxe-column field="body" title="通知内容" min-width="210">
          <template #default="{ row }">
            <span class="outbox-body" :title="row.body">{{ oneLine(row.body) }}</span>
          </template>
        </vxe-column>
        <vxe-column field="status" title="状态" width="104">
          <template #default="{ row }">
            <n-tag size="small" :type="statusType(row.status)">{{ row.status }}</n-tag>
            <span
              v-if="row.feishu_message_id"
              class="cell-sub"
              :title="row.feishu_message_id"
            >
              {{ row.feishu_message_id }}
            </span>
          </template>
        </vxe-column>
        <vxe-column field="attempts" title="失败轮次" width="84" align="center">
          <template #default="{ row }">
            <span v-if="row.attempts" class="tabular-nums">{{ row.attempts }}</span>
            <span v-else class="note" style="margin: 0">—</span>
          </template>
        </vxe-column>
        <vxe-column field="created_at" title="时间" width="156">
          <template #default="{ row }">
            <span class="tabular-nums">{{ formatDateTime(row.created_at) }}</span>
            <span v-if="row.sent_at" class="cell-sub tabular-nums">
              发送 {{ formatDateTime(row.sent_at) }}
            </span>
          </template>
        </vxe-column>
        <vxe-column field="last_error" title="失败原因" min-width="160">
          <template #default="{ row }">
            <span v-if="row.last_error" class="err-text" :title="row.last_error">
              {{ row.last_error }}
            </span>
            <span v-else class="note" style="margin: 0">—</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="72">
          <template #default="{ row }">
            <n-button
              v-if="row.status === '失败' || row.status === '已跳过'"
              size="small"
              :loading="busyId === row.id"
              @click="retry(row)"
            >
              重试
            </n-button>
            <span v-else class="note" style="margin: 0">—</span>
          </template>
        </vxe-column>
      </vxe-table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api/index.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'
import { roleName } from '../terms.js'
import { tableHeightFor } from '../utils/tableHeight.js'

const events = ref([])
const subs = ref({})          // { event_type: 'subscribed' | 'unsubscribed' | null }
const subsLoading = ref(false)
const subsError = ref(null)

const outbox = ref([])
// 表格高度：行少贴合内容，行多封顶 560 内滚
const outboxHeight = computed(() => tableHeightFor(outbox.value))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: outboxTable } = useTableScroll(outbox, 'notifications-outbox')
const outboxLoading = ref(false)
const outboxError = ref(null)
const statusFilter = ref(null)
/** 发送记录的事件类型筛选（后端 /api/notification/outbox?event_type= 一直支持）。 */
const eventTypeFilter = ref(null)
const busyId = ref('')

const loadError = computed(() => subsError.value || outboxError.value)

/** 事件筛选项：直接用订阅列表里的事件（同一批事件类型，别写死两份）。 */
const eventTypeOptions = computed(() => [
  { label: '全部事件', value: null },
  ...events.value.map((e) => ({ label: e.label, value: e.key })),
])

const statusOptions = [
  { label: '待发', value: '待发' },
  { label: '已发', value: '已发' },
  { label: '失败', value: '失败' },
  { label: '已跳过', value: '已跳过' },
]

const outboxEmpty = computed(() => {
  if (outboxLoading.value) return '加载中…'
  if (outboxError.value) return '加载失败，请点上方「重试」'
  return '还没有通知发送记录。'
})

const subStats = computed(() => {
  const out = { subscribed: 0, unsubscribed: 0, defaults: 0 }
  for (const e of events.value) {
    const s = subs.value[e.key]
    if (s === 'subscribed') out.subscribed += 1
    else if (s === 'unsubscribed') out.unsubscribed += 1
    else out.defaults += 1
  }
  return out
})

function stateOf(key) {
  return subs.value[key] ?? null
}

function defaultRoleText(e) {
  if ((e.default_roles || []).length) {
    return e.default_roles.map((r) => roleName(r)).join('、')
  }
  // 不是按角色广播的事件（指派研发只通知本人、阻塞通知负责人）
  return e.default_hint || '不通知'
}

function statusType(s) {
  if (s === '已发') return 'success'
  if (s === '失败') return 'error'
  if (s === '已跳过') return 'default'
  return 'warning'
}

/**
 * 拉订阅状态。
 *
 * keepOptimistic：保留「正在飞行中的操作」的乐观状态，
 * 只把其余 key 用服务端数据覆盖。
 * 失败回滚时要用 —— 整体刷新会把用户刚点的那个复选框也盖回去，
 * 界面就出现「点了又弹回去」。
 */
async function loadSubs({ keepOptimistic = false } = {}) {
  subsLoading.value = true
  subsError.value = null
  try {
    const rows = await api.notificationSubscriptions()
    const map = {}
    for (const r of rows) map[r.event_type] = r.state
    if (keepOptimistic) {
      // 正在飞行的操作：那些 key 保留本地乐观值，其余用服务端数据。
      // 没有更新的操作在飞时，失败的那个 key 才该被服务端数据覆盖。
      for (const [k, n] of subsPending.entries()) {
        if (n > 0 && subs.value[k] !== undefined) map[k] = subs.value[k]
      }
    }
    subs.value = map
    events.value = await api.notificationEventTypes()
  } catch (e) {
    subsError.value = e
  } finally {
    subsLoading.value = false
  }
}

/**
 * 订阅切换：按事件类型串行化。
 *
 * 为什么不能各发各的：
 * 后端 set_subscription 是按 (user, event_type) 的 upsert，
 * **后到的请求赢**。而前端并发发两个请求时，响应顺序不保证 ——
 * 界面显示的是「最后一次点的」，服务端存的是「最后到达的」。
 * 两者可能相反，用户就看到「以为订阅了但其实没订阅」→ 通知静默丢失。
 *
 * 为什么串行化能解决：
 * 同一个 event_type 的操作排成一条队，后发的排在后面，
 * 于是到达顺序 = 发起顺序，服务端的最终状态 = 用户最后的意图。
 *
 * 回滚值也不能用「当前值」：连点两次时，第二次读到的是第一次的乐观值，
 * 而不是操作前的真实值。改成按操作序号记账：
 * 只有当这次操作仍是该 key 的**最后一次**时才回滚，
 * 否则说明用户后来又改主意了，这次失败不该动界面。
 */
const subsQueue = new Map() // event_type → Promise（串行链）
const subsPending = new Map() // event_type → 还没落地的操作数
const subsSeq = new Map() // event_type → 发起序号
let subsSeqCounter = 0

/**
 * 设置某一种事件的订阅状态。
 *
 * 三种状态（界面上是三个并列的按钮，不是三态复选框）：
 *   'subscribed'   只发给我
 *   null           按角色发（默认）—— 没有订阅行
 *   'unsubscribed' 不发给我
 *
 * 三态走同一个函数，因为它们**共用同一套并发处理**：
 * 同一 event_type 的请求必须按发起顺序到达服务端（后到的赢），
 * 所以每个 key 一条串行链 + 发起序号记账。
 */
function setSubState(key, next) {
  // 乐观更新：界面立刻响应，不等网络
  const seq = ++subsSeqCounter
  subsSeq.set(key, seq)
  subs.value = { ...subs.value, [key]: next }
  subsPending.set(key, (subsPending.get(key) || 0) + 1)

  // 接到该 key 的队尾，保证同一 event_type 的请求按发起顺序到达服务端
  const prev = subsQueue.get(key) || Promise.resolve()
  const task = prev
    .catch(() => {}) // 前一个失败不阻断队列
    .then(() =>
      next === null
        ? api.resetNotificationSubscription(key)
        : api.setNotificationSubscriptions([
            { event_type: key, subscribed: next === 'subscribed' },
          ])
    )
    .then(() => {
      if (subsSeq.get(key) !== seq) return // 用户后来又改主意了，别用旧结果提示
      notify.success(
        next === 'subscribed'
          ? '以后只发给我'
          : next === 'unsubscribed'
            ? '以后不发给我'
            : '以后按角色发'
      )
    })
    .catch((e) => {
      if (subsSeq.get(key) !== seq) return // 同上：不是最后一次意图就静默
      // 回滚：回到服务端现在的真实状态，而不是本地猜的值。
      // 只在「没有更新的操作在飞」时才整体刷新 ——
      // 有的话刷新会把那条正在飞的乐观状态一起盖掉。
      loadSubs({ keepOptimistic: true })
      notify.error(e)
    })
    .finally(() => {
      const n = (subsPending.get(key) || 1) - 1
      if (n <= 0) subsPending.delete(key)
      else subsPending.set(key, n)
    })
  subsQueue.set(key, task)
  return task
}

/** 选「只发给我」/「不发给我」 */
function toggle(key, checked) {
  return setSubState(key, checked ? 'subscribed' : 'unsubscribed')
}

/** 选「按角色发」（恢复默认） */
function setDefault(key) {
  return setSubState(key, null)
}

async function loadOutbox() {
  outboxLoading.value = true
  outboxError.value = null
  try {
    const params = {}
    if (statusFilter.value) params.status = statusFilter.value
    if (eventTypeFilter.value) params.event_type = eventTypeFilter.value
    outbox.value = await api.notificationOutbox(params)
  } catch (e) {
    outboxError.value = e
  } finally {
    outboxLoading.value = false
  }
}

async function retry(row) {
  const ok = await confirm({
    title: '重试这条通知？',
    content: '会重新放回发送队列（幂等键不变，不会重复发送）。',
    positiveText: '重试',
    type: 'info',
  })
  if (!ok) return
  busyId.value = row.id
  try {
    await api.retryNotification(row.id)
    notify.success('已重新排队')
    loadOutbox()
  } catch (e) {
    notify.error(e)
  } finally {
    busyId.value = ''
  }
}

/** 表格里的通知正文压成单行摘要（完整正文在 title 提示里看） */
function oneLine(text) {
  return String(text || '').replace(/\s*\n\s*/g, ' · ').trim()
}

function reload() {
  loadSubs()
  loadOutbox()
}

onMounted(reload)
</script>

<style scoped>
.outbox-toolbar {
  margin-bottom: 0;
}
.sub-card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--pm-gap-12);
  flex-wrap: wrap;
  width: 100%;
}
.sub-head-left {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
}
.sub-stats {
  display: inline-flex;
  align-items: baseline;
  gap: var(--pm-gap-10);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.sub-stats b {
  font-weight: 600;
  color: var(--pm-ink);
}
.sub-legend {
  margin: 0;
}
.sub-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--pm-gap-8) var(--pm-gap-12);
}
.sub-row {
  display: flex;
  align-items: flex-start;
  gap: var(--pm-gap-10);
  padding: var(--pm-gap-10) var(--pm-gap-12);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  background: var(--pm-ground);
  transition: border-color var(--pm-dur) var(--pm-ease),
    background-color var(--pm-dur) var(--pm-ease);
}
.sub-row:hover {
  border-color: var(--pm-line-strong);
  background: var(--pm-surface);
}
.sub-row--on {
  border-color: var(--pm-accent-soft);
  background: var(--pm-accent-subtle);
}
.sub-text {
  flex: 1;
  min-width: 0;
}
.sub-title {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-6) var(--pm-gap-8);
  flex-wrap: wrap;
}
.sub-label {
  font-size: var(--pm-text-body);
  font-weight: 600;
  color: var(--pm-ink);
}
.sub-desc {
  margin: 4px 0 0;
  line-height: 1.55;
}
/* 三态按钮组：替代三态复选框。
   复选框的「半选」是界面里最难懂的状态 —— 用户得先读图例才知道半选是
   「按角色发」，而且点两次才看得出区别。改成三个并列按钮后，
   选哪个就是哪个，不用推理。

   视觉上按 segmented control 做：一组按钮互斥，选中的那个压深色。
   不用每个按钮都装边框（三个框套在一起会碎），改成整组一个底槽。 */
.sub-choice {
  display: inline-flex;
  margin-top: var(--pm-gap-8);
  padding: 2px;
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  background: var(--pm-layer);
  gap: 2px;
}
.sub-choice-btn {
  appearance: none;
  border: 0;
  background: transparent;
  border-radius: calc(var(--pm-radius) - 1px);
  font-family: inherit;
  font-size: var(--pm-text-caption);
  line-height: 1.4;
  color: var(--pm-ink-soft);
  padding: 5px 10px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--pm-dur) var(--pm-ease),
    color var(--pm-dur) var(--pm-ease);
}
.sub-choice-btn:hover {
  background: var(--pm-ground);
  color: var(--pm-ink);
}
.sub-choice-btn:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 1px;
}
.sub-choice-btn--on {
  background: var(--pm-ink);
  color: var(--pm-ground);
  font-weight: 500;
}
.sub-choice-btn--on:hover {
  background: var(--pm-ink);
  color: var(--pm-ground);
}
.sub-foot {
  margin: var(--pm-gap-12) 0 0;
}
/* 订阅区不再用一个白卡片去装 8 张白卡片（框里套框）：
 * 标题直接落在画布上，每个订阅项自己就是一张卡。 */
.sub-card {
  padding: 0;
  margin-bottom: var(--pm-gap-20);
  background: transparent;
  border: 0;
  box-shadow: none;
}
/* 发送记录：外层 pm-card 已经有边框，里面这张表不再套第二层边框 */
.outbox-panel {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}
.outbox-table :deep(.vxe-body--row) {
  height: auto;
}
.outbox-table :deep(.vxe-body--column .vxe-cell) {
  height: auto !important;
  overflow: visible;
  padding-top: 8px;
  padding-bottom: 8px;
}
.outbox-table :deep(.vxe-body--column .vxe-cell--wrapper) {
  white-space: normal;
  overflow: visible;
  text-overflow: clip;
  height: auto;
}
.outbox-event {
  font-weight: 500;
  color: var(--pm-ink);
}
.outbox-body {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  white-space: normal;
  word-break: break-word;
  line-height: 1.45;
  max-width: 100%;
  color: var(--pm-ink-soft);
}
.err-text {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  white-space: normal;
  word-break: break-word;
  line-height: 1.45;
  max-width: 100%;
  color: var(--pm-danger);
}
/* 半选（= 按默认路由发送）必须一眼看得见：
 * naive-ui 的半选横杠用的是 --n-check-mark-color，默认 #FFF ——
 * 白色横杠画在浅灰底上几乎不可见，「默认」看起来跟「没勾」一样。
 * 这里把半选横杠染成墨色，并给底色一点对比。 */
.sub-row :deep(.n-checkbox--indeterminate .n-checkbox-box) {
  background-color: var(--pm-layer);
}
.sub-row :deep(.n-checkbox--indeterminate .n-checkbox-box__border) {
  border-color: var(--pm-line-strong);
}
.sub-row :deep(.n-checkbox--indeterminate .n-checkbox-icon) {
  color: var(--pm-ink);
}
.sub-row :deep(.n-checkbox--indeterminate .n-checkbox-icon .line-icon) {
  fill: var(--pm-ink);
}
.body-text {
  white-space: pre-line;
  line-height: 1.5;
}
@media (max-width: 980px) {
  .sub-list {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
