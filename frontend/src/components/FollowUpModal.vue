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
    class="fu-modal"
    :style="{ width: 'min(720px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <!-- 头部：标识 + 标题 + 状态 -->
    <header class="fu-head">
      <div class="fu-head-top">
        <span class="fu-id">
          <span class="fu-glyph" aria-hidden="true">
            <svg viewBox="0 0 16 16" width="14" height="14">
              <path
                d="M8 1.6 14 4.8v6.4L8 14.4 2 11.2V4.8z"
                fill="none"
                stroke="currentColor"
                stroke-width="1.2"
                stroke-linejoin="round"
              />
              <path
                d="M2 4.8 8 8l6-3.2M8 8v6.4"
                fill="none"
                stroke="currentColor"
                stroke-width="1.2"
                stroke-linejoin="round"
              />
            </svg>
          </span>
          <span class="tabular-nums">{{ item?.id || '—' }}</span>
        </span>
        <span class="fu-status">
          <span class="pm-dot" :class="`pm-dot--${item?.status || '待处理'}`" />
          {{ item?.status || '—' }}
        </span>
      </div>
      <h2 class="fu-title">{{ item?.title || '工单详情' }}</h2>
    </header>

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
        <dt>优先级</dt>
        <dd>{{ item?.priority || item?.severity || '—' }}</dd>
      </div>
      <div class="fu-field">
        <dt>严重度</dt>
        <dd>
          <span class="pm-dot" :class="`pm-dot--${item?.severity || 'P3'}`" />
          {{ item?.severity || '—' }}
        </dd>
      </div>
      <div class="fu-field">
        <dt>责任归属</dt>
        <dd>{{ item?.responsibility || '—' }}</dd>
      </div>
      <div class="fu-field">
        <dt>被打回次数</dt>
        <dd class="tabular-nums">{{ item?.reopen_count ?? 0 }}</dd>
      </div>
      <div class="fu-field">
        <dt>所属项目</dt>
        <dd>{{ projectName || item?.project_id || '—' }}</dd>
      </div>
    </dl>

    <!-- 事件时间线：跨纠错链，服务端已按链返回 -->
    <section class="fu-timeline" aria-labelledby="fu-timeline-title">
      <h3 id="fu-timeline-title" class="fu-section-title">事件时间线</h3>
      <p v-if="eventsLoading" class="fu-muted">加载中…</p>
      <p v-else-if="!events.length" class="fu-muted">还没有事件记录。</p>
      <ol v-else class="fu-events">
        <li v-for="ev in events" :key="ev.id" class="fu-event">
          <span class="fu-event-dot" aria-hidden="true" />
          <span class="fu-event-type">{{ eventLabel(ev.type) }}</span>
          <span class="fu-event-at tabular-nums">{{ formatDateTime(ev.at) }}</span>
          <span v-if="ev.payload" class="fu-event-payload">{{ ev.payload }}</span>
        </li>
      </ol>
    </section>

    <footer class="fu-foot">
      <div class="fu-foot-note">
        <!-- 状态机到终态后没有下一步操作 -->
        <span v-if="!actions.length" class="fu-muted">
          {{ terminalNote(props.item?.status) }}
        </span>
        <span v-else class="fu-muted">下一步：</span>
      </div>
      <n-space>
        <n-button
          v-for="a in actions"
          :key="a.key"
          :type="a.tone === 'primary' ? 'primary' : 'default'"
          :loading="busy"
          :disabled="busy"
          @click="act(a.target)"
        >
          {{ a.label }}
        </n-button>
        <n-button :disabled="busy" @click="close">关闭</n-button>
      </n-space>
    </footer>
  </n-modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { actionsFor, runTransition, terminalNote } from '../followUpState.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 工单对象；不传时只显示空壳 */
  item: { type: Object, default: null },
  /** 项目名（列表接口只给 project_id，这里补一个人类可读的名字） */
  projectName: { type: String, default: '' },
})
const emit = defineEmits(['update:show', 'changed'])

const events = ref([])
const eventsLoading = ref(false)
const error = ref(null)
const busy = ref(false)

/** 当前工单能做的动作（与表格、看板共用 actionsFor，三处语义一致） */
const actions = computed(() => actionsFor(props.item).primary)

/** 事件类型 → 人话。服务端写的是「状态转移」「复验不通过」「纠错」。 */
function eventLabel(type) {
  if (type === '复验不通过') return '复验不通过'
  if (type === '纠错') return '纠错'
  if (type === '状态转移') return '状态转移'
  return type
}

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

async function act(target) {
  if (busy.value || !props.item?.id) return
  busy.value = true
  try {
    await runTransition(props.item.status, target, api, props.item.id)
    notify.success(`已更新为「${target}」`)
    emit('changed')
  } catch (e) {
    // 服务端拒绝（非法转移 / 越权）：弹窗不关，把原因告诉用户
    notify.error(e)
  } finally {
    busy.value = false
  }
}

function close() {
  emit('update:show', false)
}

function onUpdateShow(v) {
  if (!v) close()
}
</script>

<style scoped>
/* 弹窗本体：纸白底、8px 圆角、发丝线 */
:deep(.n-card) {
  border-radius: 8px;
  background: var(--pm-ground);
}

.fu-head {
  margin-bottom: var(--pm-gap-18);
}

.fu-head-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-6);
}

/* 标识：淡色方形底 + 立方体图标 + 等宽 id */
.fu-id {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-6);
  font-size: var(--pm-text-caption);
  line-height: 14px;
  font-weight: 500;
  color: var(--pm-ink-ghost);
}

.fu-glyph {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 4px;
  background: var(--pm-accent-subtle);
  color: var(--pm-accent);
}

/* 状态：色点 + 文字（颜色只是辅助，文字锚定语义） */
.fu-status {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-6);
  font-size: var(--pm-text-caption);
  line-height: 14px;
  color: var(--pm-ink-soft);
}

/* 标题：500 字重、14/22 */
.fu-title {
  margin: 0;
  font-size: var(--pm-text-page);
  line-height: 26px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--pm-ink);
  word-break: break-word;
}

/* 问题详情（打回时填的补充说明）：保留换行 */
.fu-detail {
  margin: 0 0 var(--pm-gap-16);
  font-size: var(--pm-text-body);
  line-height: 1.6;
  color: var(--pm-ink-soft);
  white-space: pre-line;
  word-break: break-word;
}

/* 字段区：两列，标签在上（Plane 的 caption 用法） */
.fu-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--pm-gap-14) var(--pm-gap-24);
  margin: 0 0 var(--pm-gap-20);
  padding: var(--pm-gap-14) var(--pm-gap-16);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
  background: var(--pm-surface);
}

.fu-field dt {
  font-size: var(--pm-text-caption);
  line-height: 14px;
  color: var(--pm-ink-ghost);
  margin-bottom: var(--pm-gap-4);
}

.fu-field dd {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--pm-gap-6);
  font-size: var(--pm-text-body);
  line-height: 20px;
  font-weight: 450;
  color: var(--pm-ink);
}

/* 时间线 */
.fu-section-title {
  margin: 0 0 var(--pm-gap-10);
  font-size: var(--pm-text-body);
  line-height: 20px;
  font-weight: 500;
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
  align-items: baseline;
  gap: var(--pm-gap-10);
  /* 时间线行内距 9px：不在间距刻度上（表格行距特例） */
  padding: 9px 0;
  border-bottom: 1px solid var(--pm-line);
  font-size: var(--pm-text-body);
  line-height: 20px;
}

/* 事件点：小圆点，不抢注意力 */
.fu-event-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--pm-line-strong);
  flex: none;
  transform: translateY(-1px);
}

.fu-event-type {
  font-weight: 500;
  color: var(--pm-ink);
}

.fu-event-at {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}

.fu-event-payload {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-faint);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fu-muted {
  font-size: var(--pm-text-body);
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
  padding: var(--pm-gap-8) var(--pm-gap-12);
  margin-bottom: var(--pm-gap-16);
  border: 1px solid var(--pm-line-strong);
  border-radius: var(--pm-radius);
  background: var(--pm-layer);
  font-size: var(--pm-text-body);
  color: var(--pm-ink-soft);
}

/* 底部：说明在左，操作在右 */
.fu-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-16);
  margin-top: var(--pm-gap-20);
  padding-top: 14px;
  border-top: 1px solid var(--pm-line);
}

.fu-foot-note {
  min-width: 0;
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
