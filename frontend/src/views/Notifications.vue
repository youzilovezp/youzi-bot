<template>
  <div>
    <header class="yz-page-head">
      <div class="yz-page-head__main">
        <h2 id="page-title" class="yz-page-head__title">通知</h2>
        <p class="yz-page-head__sub">
          你收到和发出的指派通知。只在指派给某人时发送。
        </p>
      </div>
      <div class="yz-page-head__actions">
        <YzButton :loading="outboxLoading" @click="loadOutbox">刷新</YzButton>
      </div>
    </header>

    <div v-if="outboxError" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(outboxError) }}</span>
      <YzButton size="sm" @click="loadOutbox">重试</YzButton>
    </div>

    <div class="yz-card">
      <div class="yz-card__head outbox-head">
        <h3 class="yz-card__title">我的通知记录</h3>
        <!-- compact 形态：标签在左的横排，控件在右 ——
             与看板筛选条同一套骨架。全站只有这一处是「卡片头内的筛选」，
             但骨架一致，间距与对齐就不会各页各样。 -->
        <YzFilterBar compact>
          <!-- 宽度挂在包裹层：YzSelect 的根不渲染 DOM，class 落不到触发器上 -->
          <div class="yz-filter-item__control outbox-direction-filter">
            <YzSelect
              v-model="directionFilter"
              :options="directionOptions"
              aria-label="按方向筛选"
              clearable
              placeholder="全部方向"
              @update:model-value="loadOutbox"
            />
          </div>
          <div class="yz-filter-item__control outbox-event-filter">
            <YzSelect
              v-model="eventTypeFilter"
              :options="eventTypeOptions"
              aria-label="按事件筛选"
              clearable
              placeholder="全部事件"
              @update:model-value="loadOutbox"
            />
          </div>
          <div class="yz-filter-item__control outbox-status-filter">
            <YzSelect
              v-model="statusFilter"
              :options="statusOptions"
              aria-label="按状态筛选"
              clearable
              placeholder="全部状态"
              @update:model-value="loadOutbox"
            />
          </div>
        </YzFilterBar>
      </div>

      <div class="outbox-panel">
        <vxe-table
          ref="outboxTable"
          class="outbox-table yz-table-fixed-right"
          show-overflow="title"
          :data="outbox"
          :height="outboxHeight"
          :empty-text="outboxEmpty"
        >
          <template #empty>
            <EmptyState
              :title="outboxEmptyTitle"
              :description="outboxEmptyDesc"
            />
          </template>
          <vxe-column field="direction" title="方向" width="72">
            <template #default="{ row }">
              <span
                v-if="row.direction"
                class="outbox-dir"
                :class="row.direction === '发出的' ? 'outbox-dir--out' : 'outbox-dir--in'"
              >
                {{ row.direction }}
              </span>
              <span v-else class="yz-note yz-note--inline">—</span>
            </template>
          </vxe-column>
          <vxe-column field="event_type" title="事件" width="104">
            <template #default="{ row }">
              <span class="outbox-event">{{ row.event_label || row.event_type }}</span>
            </template>
          </vxe-column>
          <!-- 两行长文本（通知内容 / 失败原因）在 vxe 4.x 里做不到：
               vxe 给行写的是固定 inline height，放不下第二行就会被裁
               （实测一直裁掉下半截）。所以这两列跟其它表一样走
               单行省略号 + 悬浮 title 看全文 —— 全站一个行为，
               也不给一行高的表格白白加高。 -->
          <vxe-column field="body" title="通知内容" min-width="220">
            <template #default="{ row }">
              <span class="outbox-body" :title="row.body">{{ oneLine(row.body) }}</span>
            </template>
          </vxe-column>
          <vxe-column field="counterpart" title="对方" width="92">
            <template #default="{ row }">
              <span v-if="counterpart(row) !== '—'" class="outbox-peer">{{ counterpart(row) }}</span>
              <span v-else class="yz-note yz-note--inline">—</span>
            </template>
          </vxe-column>
          <vxe-column field="status" title="状态" width="88">
            <template #default="{ row }">
              <span class="yz-pill" :class="statusPillClass(row.status)">{{ row.status }}</span>
            </template>
          </vxe-column>
          <!-- 时间：只显示创建时间，发送时间放 title。
               两个时间放同一行会超出列宽（实测被截成「2026-12-30 18:2…」），
               放两行又放不下 —— vxe 的行高是固定的 40px。 -->
          <vxe-column field="created_at" title="时间" width="132">
            <template #default="{ row }">
              <span
                class="tabular-nums"
                :title="row.sent_at ? `发送 ${formatDateTime(row.sent_at)}` : null"
              >
                {{ formatDateTime(row.created_at) }}
              </span>
            </template>
          </vxe-column>
          <vxe-column field="last_error" title="失败原因" width="200">
            <template #default="{ row }">
              <span
                v-if="row.last_error"
                class="err-text"
                :title="friendlyError(row.last_error)"
              >
                {{ row.last_error_short || rawError(row.last_error) }}
              </span>
              <span v-else class="yz-note yz-note--inline">—</span>
            </template>
          </vxe-column>
          <!-- 操作列固定在右侧：通知表 9 列合计超出一屏，
               「重试」是失败通知唯一的补救入口，不能被横向裁在屏幕外。 -->
          <vxe-column title="操作" width="76" fixed="right">
            <template #default="{ row }">
              <div v-if="row.status === '失败' || row.status === '已跳过'" class="action-cell yz-action-cell">
                <YzButton
                  :loading="busyId === row.id"
                  :disabled="busyId === row.id"
                  @click="retry(row)"
                >
                  重试
                </YzButton>
              </div>
              <span v-else class="yz-note yz-note--inline">—</span>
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
import { tableHeightFor } from '../utils/tableHeight.js'
import EmptyState from '../components/EmptyState.vue'
import YzButton from '../components/ui/YzButton.vue'
import YzFilterBar from '../components/ui/YzFilterBar.vue'
import YzSelect from '../components/ui/YzSelect.vue'

const outbox = ref([])
// 表格高度：行少贴合内容，行多封顶内滚
const outboxHeight = computed(() => tableHeightFor(outbox.value, { row: 56, min: 120 }))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: outboxTable } = useTableScroll(outbox, 'notifications-outbox')
const outboxLoading = ref(false)
const outboxError = ref(null)
const statusFilter = ref(null)
const eventTypeFilter = ref(null)
const directionFilter = ref(null)
const busyId = ref('')

// 方向：同一条通知，收件人看到的是「收到的」，发件人看到的是「发出的」
const directionOptions = [
  { label: '收到的', value: '收到的' },
  { label: '发出的', value: '发出的' },
]

// 事件就两类 + 一条系统告警（见 src/pmtool/services/notification_events.py）
const eventTypeOptions = [
  { label: '指派了项目负责人', value: 'dev.assigned' },
  { label: '指派了工单负责人', value: 'follow_up.assigned' },
  { label: '投递失败提醒', value: 'system.notify_failed' },
]

const statusOptions = [
  { label: '待发', value: '待发' },
  { label: '已发', value: '已发' },
  { label: '失败', value: '失败' },
  { label: '已跳过', value: '已跳过' },
]

const outboxEmptyTitle = computed(() => {
  if (outboxLoading.value) return '正在加载…'
  if (outboxError.value) return '加载失败'
  return '还没有通知记录'
})
const outboxEmptyDesc = computed(() => {
  if (outboxLoading.value) return '请稍候'
  if (outboxError.value) return '点右上角「刷新」或上方「重试」重新加载。'
  return '有项目或工单被指派时，记录会出现在这里。'
})
const outboxEmpty = computed(() => outboxEmptyDesc.value)

/** 失败原因里的英文错误码前缀换成中文，不重复显示两遍 */
function friendlyError(raw) {
  return String(raw || '').replace(/^发送失败[:：]\s*/u, '飞书发送失败：')
}

/** 后端没给短版时的兜底：至少去掉「发送失败:」前缀，
 *  免得整列都是重复的四个字。真正的短版由服务端算（错误码表在那边）。 */
function rawError(raw) {
  return String(raw || '').replace(/^发送失败[:：]\s*/u, '')
}

/** 状态药丸的色调：投出去的是「已发」（完成绿），没投出去的是「失败」（红）/「已跳过」（灰）。
 *  映射成 app.css 里现成的药丸修饰类（--已关闭=绿、--P0=红、--plain=灰、--待处理=待办），
 *  免得为四个状态再复制一套色值。 */
const STATUS_PILL = {
  已发: 'yz-pill--已关闭',
  失败: 'yz-pill--P0',
  已跳过: 'yz-pill--plain',
  待发: 'yz-pill--待处理',
}
function statusPillClass(s) {
  return STATUS_PILL[s] || 'yz-pill--plain'
}

/** 「对方」列：收到的是发件人，发出的是收件人；系统告警没有发件人 */
function counterpart(row) {
  if (row.direction === '发出的') {
    return (row.recipient_names || []).join('、') || '—'
  }
  if (row.actor_name) return row.actor_name
  return row.event_type === 'system.notify_failed' ? '系统' : '—'
}

async function loadOutbox() {
  outboxLoading.value = true
  outboxError.value = null
  try {
    // mine=1：只要和我相关的 —— 收到的（收件人是我）+ 发出的（我把项目/工单指派给了别人）。
    // 通知页是每个人自己的记录，不相干的人的流水不混进来。
    const params = { mine: 1 }
    if (directionFilter.value) params.direction = directionFilter.value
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
    content: '会重新放回发送队列，同一条不会发两遍。',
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

onMounted(loadOutbox)
</script>

<style scoped>
.outbox-head {
  padding-bottom: 0.75rem;
}
.outbox-direction-filter { width: 8.5rem; }
.outbox-event-filter { width: 12rem; }
.outbox-status-filter { width: 9rem; }
/* 方向药丸：收到的用强调色，发出的用完成绿（都在自己的浅底上 ≥4.5:1） */
.outbox-dir {
  display: inline-flex;
  align-items: center;
  height: 1.375rem;
  padding: 0 0.5rem;
  border-radius: var(--yz-radius-pill);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
.outbox-dir--in {
  color: var(--yz-accent-on-tint);
  background: var(--yz-accent-tint);
}
.outbox-dir--out {
  color: var(--yz-pill-done-fg);
  background: var(--yz-pill-done-bg);
}
.outbox-peer {
  color: var(--yz-ink-soft);
}
/* 发送记录：外层 yz-card 已经有边框，表格贴卡片边即可（不再套一层面板） */
.outbox-panel {
  border-top: 1px solid var(--yz-line);
}
.outbox-table :deep(.vxe-body--row) {
  height: auto;
}
.outbox-event {
  font-weight: 500;
  color: var(--yz-ink);
}
/* 单行 + 省略号：vxe 的 show-overflow="title" 负责截断与悬浮全文，
   这里只要保证文字不被折行（折行会把行撑高，而 vxe 的行高是固定的）。 */
.outbox-body {
  display: block;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  max-width: 100%;
  color: var(--yz-ink-soft);
}
.err-text {
  display: block;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  max-width: 100%;
  color: var(--yz-danger-strong);
}
.yz-note--inline {
  margin: 0;
}
@media (max-width: 640px) {
  .outbox-direction-filter,
  .outbox-event-filter,
  .outbox-status-filter { width: 100%; }
}
</style>
