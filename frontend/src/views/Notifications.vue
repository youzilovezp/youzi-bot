<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">通知</h2>
        <p class="pm-page-sub">
          只在「指派」时私聊被指派的本人（指派项目负责人、指派工单负责人）。
          这份发送记录所有成员都能看，谁被指派了什么、发没发出去，人人在同一个页面上对得到。
        </p>
      </div>
    </header>

    <div v-if="outboxError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(outboxError) }}</span>
      <n-button size="small" @click="loadOutbox">重试</n-button>
    </div>

    <div class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">发送记录</h3>
        <div class="pm-toolbar outbox-toolbar">
          <n-select
            v-model:value="eventTypeFilter"
            :options="eventTypeOptions"
            aria-label="按事件筛选"
            clearable
            placeholder="全部事件"
            style="width: 190px"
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
        <vxe-column field="event_type" title="事件" width="140">
          <template #default="{ row }">
            <span class="outbox-event">{{ row.event_label || row.event_type }}</span>
          </template>
        </vxe-column>
        <vxe-column field="recipient_names" title="通知谁" width="120">
          <template #default="{ row }">
            <span v-if="(row.recipient_names || []).length">
              {{ row.recipient_names.join('、') }}
            </span>
            <span v-else class="note" style="margin: 0">—</span>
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
import { tableHeightFor } from '../utils/tableHeight.js'

const outbox = ref([])
// 表格高度：行少贴合内容，行多封顶内滚
const outboxHeight = computed(() => tableHeightFor(outbox.value))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: outboxTable } = useTableScroll(outbox, 'notifications-outbox')
const outboxLoading = ref(false)
const outboxError = ref(null)
const statusFilter = ref(null)
const eventTypeFilter = ref(null)
const busyId = ref('')

// 事件就两类 + 一条系统告警（见 src/pmtool/services/notification_events.py）
const eventTypeOptions = [
  { label: '指派了项目负责人', value: 'dev.assigned' },
  { label: '指派了工单负责人', value: 'follow_up.assigned' },
  { label: '通知没发出去', value: 'system.notify_failed' },
]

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

function statusType(s) {
  if (s === '已发') return 'success'
  if (s === '失败') return 'error'
  if (s === '已跳过') return 'default'
  return 'warning'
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
</style>
