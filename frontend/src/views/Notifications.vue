<template>
  <div>
    <h2 id="page-title">通知</h2>
    <div class="note">
      订阅你想收到的通知（粒度：人 × 事件类型），并查看通知的发送记录。
      没订阅过的事件按默认角色路由发送；显式退订的事件不会再发给你。
    </div>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <!-- 订阅 -->
    <n-card title="我的订阅" style="margin-bottom: 16px">
      <div v-if="subsError" class="retry-bar" role="alert">
        <span>订阅加载失败：{{ errorText(subsError) }}</span>
        <n-button size="small" @click="loadSubs">重试</n-button>
      </div>

      <n-spin :show="subsLoading" :delay="SPIN_DELAY_MS">
        <div
          v-for="e in events"
          :key="e.key"
          class="sub-row"
          :aria-invalid="subsError ? 'true' : undefined"
        >
          <n-checkbox
            :checked="isSubscribed(e.key)"
            :aria-label="`订阅${e.label}`"
            @update:checked="(v) => toggle(e.key, v)"
          />
          <div class="sub-text">
            <div class="sub-title">
              {{ e.label }}
              <span class="note" style="margin: 0">{{ e.key }}</span>
              <n-tag v-if="stateOf(e.key) === 'subscribed'" size="small" type="success">
                已订阅
              </n-tag>
              <n-tag v-else-if="stateOf(e.key) === 'unsubscribed'" size="small" type="default">
                已退订
              </n-tag>
              <n-tag v-else size="small" type="warning">默认（{{ defaultRoleText(e) }}）</n-tag>
            </div>
            <div class="note" style="margin: 0">{{ e.description }}</div>
          </div>
        </div>
      </n-spin>

      <div class="note" style="margin-top: 10px">
        退订只影响你自己，不会改别人的通知。
      </div>
    </n-card>

    <!-- 发送记录 -->
    <n-card title="发送记录">
      <n-space style="margin-bottom: 10px">
        <n-select
          v-model:value="statusFilter"
          :options="statusOptions"
          aria-label="按状态筛选"
          clearable
          placeholder="全部状态"
          style="width: 150px"
          @update:value="loadOutbox"
        />
        <n-button :loading="outboxLoading" @click="loadOutbox">刷新</n-button>
      </n-space>

      <vxe-table
        ref="outboxTable"
        border
        show-overflow="title"
        :data="outbox"
        height="320"
        :empty-text="outboxEmpty"
      >
        <vxe-column field="event_type" title="事件" width="170">
          <template #default="{ row }">
            <span>{{ row.event_label || row.event_type }}</span>
          </template>
        </vxe-column>
        <vxe-column field="body" title="通知内容" min-width="240">
          <template #default="{ row }">
            <span class="body-text">{{ row.body }}</span>
          </template>
        </vxe-column>
        <vxe-column field="status" title="状态" width="90">
          <template #default="{ row }">
            <n-tag size="small" :type="statusType(row.status)">{{ row.status }}</n-tag>
          </template>
        </vxe-column>
        <vxe-column field="attempts" title="尝试" width="70" />
        <vxe-column
          field="created_at"
          title="创建时间"
          width="190"
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column
          field="sent_at"
          title="发送时间"
          width="190"
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column field="last_error" title="失败原因" min-width="220">
          <template #default="{ row }">
            <span v-if="row.last_error" class="err-text">{{ row.last_error }}</span>
            <span v-else class="note" style="margin: 0">—</span>
          </template>
        </vxe-column>
        <vxe-column field="feishu_message_id" title="飞书消息 ID" min-width="240">
          <template #default="{ row }">
            <span v-if="row.feishu_message_id" class="note" style="margin: 0">
              {{ row.feishu_message_id }}
            </span>
            <span v-else class="note" style="margin: 0">—</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="100">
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
    </n-card>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api/index.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { SPIN_DELAY_MS } from '../utils/spin.js'

const events = ref([])
const subs = ref({})          // { event_type: 'subscribed' | 'unsubscribed' | null }
const subsLoading = ref(false)
const subsError = ref(null)

const outbox = ref([])
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: outboxTable } = useTableScroll(outbox, 'notifications-outbox')
const outboxLoading = ref(false)
const outboxError = ref(null)
const statusFilter = ref(null)
const busyId = ref('')

const loadError = computed(() => subsError.value || outboxError.value)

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

function stateOf(key) {
  return subs.value[key] ?? null
}

function isSubscribed(key) {
  return stateOf(key) === 'subscribed'
}

function defaultRoleText(e) {
  if ((e.default_roles || []).length) {
    const names = { qa: '验收人', lead: 'Lead', pm: 'PM', dev: '研发' }
    return e.default_roles.map((r) => names[r] || r).join('、')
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

async function loadSubs() {
  subsLoading.value = true
  subsError.value = null
  try {
    const rows = await api.notificationSubscriptions()
    const map = {}
    for (const r of rows) map[r.event_type] = r.state
    subs.value = map
    events.value = await api.notificationEventTypes()
  } catch (e) {
    subsError.value = e
  } finally {
    subsLoading.value = false
  }
}

async function toggle(key, checked) {
  const prev = subs.value[key]
  // 乐观更新，失败回滚
  subs.value = { ...subs.value, [key]: checked ? 'subscribed' : 'unsubscribed' }
  try {
    await api.setNotificationSubscriptions([
      { event_type: key, subscribed: checked },
    ])
    notify.success(checked ? '已订阅' : '已退订')
  } catch (e) {
    subs.value = { ...subs.value, [key]: prev }
    notify.error(e)
  }
}

async function loadOutbox() {
  outboxLoading.value = true
  outboxError.value = null
  try {
    outbox.value = await api.notificationOutbox(
      statusFilter.value ? { status: statusFilter.value } : {}
    )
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

function reload() {
  loadSubs()
  loadOutbox()
}

onMounted(reload)
</script>

<style scoped>
.sub-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--pm-border);
}
.sub-row:last-child {
  border-bottom: none;
}
.sub-text {
  flex: 1;
  min-width: 0;
}
.sub-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.err-text {
  color: var(--pm-danger, #d03050);
}
.body-text {
  white-space: pre-line;
  line-height: 1.5;
}
</style>
