<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">通知</h2>
        <p class="pm-page-sub">
          每个人自己的通知记录：收到的（别人把项目或工单指派给你）和发出的（你把项目或工单指派给别人）都在这里。
        </p>
      </div>
      <div class="pm-page-actions">
        <n-button :loading="outboxLoading" @click="loadOutbox">刷新</n-button>
      </div>
    </header>

    <div v-if="outboxError" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(outboxError) }}</span>
      <n-button size="small" @click="loadOutbox">重试</n-button>
    </div>

    <div class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">我的通知记录</h3>
        <div class="pm-toolbar outbox-toolbar">
          <n-select
            v-model:value="directionFilter"
            :options="directionOptions"
            aria-label="按方向筛选"
            clearable
            placeholder="全部方向"
            class="outbox-direction-filter"
            @update:value="loadOutbox"
          />
          <n-select
            v-model:value="eventTypeFilter"
            :options="eventTypeOptions"
            aria-label="按事件筛选"
            clearable
            placeholder="全部事件"
            class="outbox-event-filter"
            @update:value="loadOutbox"
          />
          <n-select
            v-model:value="statusFilter"
            :options="statusOptions"
            aria-label="按状态筛选"
            clearable
            placeholder="全部状态"
            class="outbox-status-filter"
            @update:value="loadOutbox"
          />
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
        <template #empty>
          <EmptyState
            :title="outboxEmptyTitle"
            :description="outboxEmptyDesc"
          />
        </template>
        <vxe-column field="direction" title="方向" width="84">
          <template #default="{ row }">
            <span
              v-if="row.direction"
              class="outbox-dir"
              :class="row.direction === '发出的' ? 'outbox-dir--out' : 'outbox-dir--in'"
            >
              {{ row.direction }}
            </span>
            <span v-else class="note note--inline">—</span>
          </template>
        </vxe-column>
        <vxe-column field="event_type" title="事件" width="140">
          <template #default="{ row }">
            <span class="outbox-event">{{ row.event_label || row.event_type }}</span>
          </template>
        </vxe-column>
        <vxe-column field="body" title="通知内容" min-width="260" class-name="wrap-cell">
          <template #default="{ row }">
            <span class="outbox-body" :title="row.body">{{ oneLine(row.body) }}</span>
          </template>
        </vxe-column>
        <vxe-column field="counterpart" title="对方" width="120">
          <template #default="{ row }">
            <span v-if="counterpart(row) !== '—'" class="outbox-peer">{{ counterpart(row) }}</span>
            <span v-else class="note note--inline">—</span>
          </template>
        </vxe-column>
        <vxe-column field="status" title="状态" width="104">
          <template #default="{ row }">
            <n-tag size="small" :type="statusType(row.status)">{{ row.status }}</n-tag>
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
        <vxe-column field="last_error" title="失败原因" min-width="220" class-name="wrap-cell">
          <template #default="{ row }">
            <span v-if="row.last_error" class="err-text" :title="row.last_error">
              {{ friendlyError(row.last_error) }}
            </span>
            <span v-else class="note note--inline">—</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="88">
          <template #default="{ row }">
            <div v-if="row.status === '失败' || row.status === '已跳过'" class="action-cell">
              <n-button
                size="small"
                :loading="busyId === row.id"
                :disabled="busyId === row.id"
                @click="retry(row)"
              >
                重试
              </n-button>
            </div>
            <span v-else class="note note--inline">—</span>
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
  return '别人把项目或工单指派给你、或你把项目或工单指派给别人时，记录会出现在这里。'
})
const outboxEmpty = computed(() => outboxEmptyDesc.value)

/** 失败原因里的英文错误码前缀换成中文，不重复显示两遍 */
function friendlyError(raw) {
  return String(raw || '').replace(/^发送失败[:：]\s*/u, '飞书发送失败：')
}

function statusType(s) {
  if (s === '已发') return 'success'
  if (s === '失败') return 'error'
  if (s === '已跳过') return 'default'
  return 'warning'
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
.outbox-toolbar {
  margin-bottom: 0;
}
.outbox-direction-filter { width: 8.5rem; }
.outbox-event-filter { width: 12rem; }
.outbox-status-filter { width: 9rem; }
/* 方向药丸：收到的用强调色，发出的用完成绿（都在自己的浅底上 ≥4.5:1） */
.outbox-dir {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border-radius: 999px;
  font-size: var(--pm-text-caption);
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
.outbox-dir--in {
  color: var(--pm-accent);
  background: var(--pm-accent-subtle);
}
.outbox-dir--out {
  color: var(--pm-status-done-fg);
  background: var(--pm-status-done-bg);
}
.outbox-peer {
  color: var(--pm-ink-soft);
}
/* 发送记录：外层 pm-card 已经有边框与内边距，里面这张表贴边 */
.outbox-panel {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}
.outbox-table :deep(.vxe-body--row) {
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
  color: var(--pm-danger-strong);
}
@media (max-width: 640px) {
  .outbox-direction-filter,
  .outbox-event-filter,
  .outbox-status-filter { width: 100%; }
}
</style>
