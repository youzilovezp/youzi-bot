<template>
  <!-- 工作项卡片：白底、1px 发丝线、10px 圆角、14px 内边距、浅层阴影。
       标识行：24px 来源图标 + 12px 编号 + 右上角优先级药丸；
       标题 15/21 600；meta 行：负责人头像+姓名、右侧日期；
       动作区固定在底部，顶部一条发丝线，与卡片内容分开。
       状态由所在列承载，卡片内不重复状态文字。 -->
  <div
    class="wi-card card"
    :class="{ 'card-pending': pending, 'card-chosen': chosen }"
    :data-fid="item.id"
    :data-status="item.status"
    :aria-busy="pending ? 'true' : undefined"
    :aria-label="cardLabel"
    role="group"
    tabindex="0"
    @click="onClick"
    @keydown="onKeydown"
  >
    <div class="wi-head">
      <span
        class="wi-glyph"
        :class="`pm-src--${sourceKey}`"
        :title="sourceLabel"
        aria-hidden="true"
      >
        <svg
          viewBox="0 0 16 16"
          width="14"
          height="14"
          fill="none"
          stroke="currentColor"
          stroke-width="1.4"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path v-for="(d, i) in sourcePaths" :key="i" :d="d" />
        </svg>
      </span>
      <span class="wi-id">{{ shortId }}</span>
      <span class="wi-source">{{ sourceLabel }}</span>
      <span class="wi-prio" :class="`pm-prio--${level}`" :title="severityHint(level)">
        {{ level }}
      </span>
    </div>

    <!-- 标题是真按钮：原生可聚焦、可 Enter/Space 激活 -->
    <button type="button" class="wi-title card-title" @click.stop="emit('open', item)">
      {{ item.title }}
    </button>

    <div class="wi-meta">
      <!-- 负责人：首字头像 + 姓名，头像底色统一，不暗示身份色 -->
      <span v-if="item.assignee_name" class="wi-assignee">
        <i class="wi-face" :title="item.assignee_name">{{ avatarInitial(item.assignee_name) }}</i>
        <span class="wi-assignee-name">{{ item.assignee_name }}</span>
      </span>
      <span v-else class="wi-chip wi-unassigned">未指派</span>

      <!-- 所属项目：跨项目工作台里必须能一眼看出这张工单挂在哪个项目上 -->
      <span
        v-if="item.project_name"
        class="wi-chip wi-chip-project"
        :title="item.project_name"
      >
        {{ item.project_name }}
      </span>

      <!-- 创建日期：日历 + 日期，等宽数字避免换行抖动 -->
      <span v-if="item.created_at" class="wi-chip wi-chip-date">
        <svg
          viewBox="0 0 16 16"
          width="13"
          height="13"
          fill="none"
          stroke="currentColor"
          stroke-width="1.4"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <rect x="2.5" y="3" width="11" height="10.5" rx="2" />
          <path d="M5 1.9v2.2M11 1.9v2.2M2.5 6.5h11" />
        </svg>
        {{ formatDateCompact(item.created_at) }}
      </span>
    </div>

    <!-- 内联错误：命令失败时贴在卡上 -->
    <p v-if="error" class="wi-error" role="alert">{{ error }}</p>

    <!-- 动作区：点它不触发卡片本身，keydown 只停 Enter/Space -->
    <div class="wi-actions" @click.stop @keydown="onActionsKeydown">
      <slot name="actions" />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { formatDateCompact } from '../utils/format.js'
import { severityHint } from '../terms.js'

const props = defineProps({
  /** 工单对象（列表接口的形状） */
  item: { type: Object, required: true },
  /** 乐观更新中：降低装饰层对比度并禁止交互 */
  pending: { type: Boolean, default: false },
  /** 命令失败时内联显示的错误文案 */
  error: { type: String, default: '' },
  /** 拖拽中（vuedraggable 的 chosen-class） */
  chosen: { type: Boolean, default: false },
})
const emit = defineEmits(['open'])

/**
 * 编号：后端给的业务短码（"BUG 001"）。没有时退回 id 片段。
 */
const shortId = computed(() => {
  const code = String(props.item.code || '').trim()
  if (code) return code
  return String(props.item.id || '').replace(/-/g, '').slice(0, 8)
})

/**
 * 严重度级数：P0/P1/P2/P3。
 *
 * 看板卡片与表格「严重度」列必须读同一个字段（severity）。
 * 之前卡片取 priority、表格取 severity：同一张工单（seed 里 TSK 001
 * severity=P1 / priority=P2）在看板显示 P2、表格显示 P1，同一个徽章位置
 * 两个数，用户以为数据错了。现在两处都读 severity；priority 只在
 * 工单详情里、且真的与 severity 不同时才单独列出。
 */
const level = computed(() => {
  const v = String(props.item.severity || props.item.priority || '').trim()
  return v || '—'
})

/** 卡片的无障碍名：编号 + 标题 + 状态 */
const cardLabel = computed(
  () => `工单 ${shortId.value} ${props.item.title || ''}，状态 ${props.item.status || '未知'}`
)

/**
 * 来源 → CSS 类后缀。颜色在 plane.css 的 --pm-src-* token 里。
 */
const sourceKey = computed(() => {
  const known = { 验收打回: 'reject', 日常: 'daily', 线上: 'live', 客户: 'client' }
  return known[props.item.source] || 'daily'
})

const SOURCE_LABELS = { reject: '验收打回', daily: '日常', live: '线上', client: '客户' }
const sourceLabel = computed(() => SOURCE_LABELS[sourceKey.value] || '来源')

/** 来源图标：每个来源一个可辨认的线性图形（返回、清单、闪电、客户） */
const SOURCE_ICONS = {
  reject: ['M5.2 3.2 2.6 5.8l2.6 2.6', 'M2.6 5.8h6.1a3.4 3.4 0 0 1 0 6.8H6.2'],
  daily: [
    'M4.2 2.5h7.6A1.7 1.7 0 0 1 13.5 4.2v7.6a1.7 1.7 0 0 1-1.7 1.7H4.2a1.7 1.7 0 0 1-1.7-1.7V4.2a1.7 1.7 0 0 1 1.7-1.7z',
    'm5.2 8 1.8 1.8 3.7-3.9',
  ],
  live: ['M8.8 1.8 3.7 8.9h3.2L6 14.2l5-7.1H8z'],
  client: [
    'M8 2.3a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z',
    'M3.2 13.2c.4-2.5 2.2-3.9 4.8-3.9s4.4 1.4 4.8 3.9',
  ],
}
const sourcePaths = computed(() => SOURCE_ICONS[sourceKey.value] || SOURCE_ICONS.daily)

/** 头像首字：中文取姓的第一个字，英文取首字母 */
function avatarInitial(name) {
  return String(name || '?').trim().charAt(0)
}

function onClick(e) {
  // 点了动作区（改状态/撤销）不打开详情
  if (e?.target?.closest('.wi-actions')) return
  emit('open', props.item)
}

/** 卡片根的键盘处理：只在焦点就在卡片根上时响应 Enter/Space */
function onKeydown(e) {
  if (e.target !== e.currentTarget) return
  if (e.key !== 'Enter' && e.key !== ' ') return
  e.preventDefault()
  emit('open', props.item)
}

/** 动作区只把 Enter/Space 停在这里，其余键放行 */
function onActionsKeydown(e) {
  if (e.key === 'Enter' || e.key === ' ') e.stopPropagation()
}
</script>

<style scoped>
.wi-card {
  box-sizing: border-box;
  min-width: 0;
  width: 100%;
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  padding: var(--pm-gap-14);
  box-shadow: var(--pm-shadow-card);
  cursor: grab;
  transition: border-color var(--pm-dur) var(--pm-ease),
    box-shadow var(--pm-dur) var(--pm-ease),
    transform var(--pm-dur) var(--pm-ease);
}
.wi-card:hover {
  border-color: var(--pm-line-strong);
  box-shadow: var(--pm-shadow-card-hover);
  transform: translateY(-1px);
}
.wi-card:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.wi-card--chosen,
.card-chosen {
  cursor: grabbing;
  border-color: var(--pm-accent);
  box-shadow: var(--pm-shadow-card-hover);
}
.wi-card--pending,
.card-pending {
  /* 不整体 opacity：只降装饰层，文字保持满对比度 */
  background: var(--pm-layer);
  border-color: var(--pm-line);
  box-shadow: none;
  pointer-events: none;
}
.card-pending .wi-glyph,
.card-pending .wi-meta,
.card-pending .wi-prio {
  opacity: 0.65;
}

/* 标识行 */
.wi-head {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.wi-glyph {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  display: grid;
  place-items: center;
  flex: none;
}
.wi-glyph svg {
  display: block;
}
.wi-id {
  flex: none;
  font-size: var(--pm-text-caption);
  font-weight: 500;
  line-height: 14px;
  color: var(--pm-ink-ghost);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.wi-source {
  flex: none;
  font-size: var(--pm-text-micro);
  line-height: 14px;
  color: var(--pm-ink-ghost);
  white-space: nowrap;
}
.wi-prio {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: var(--pm-text-micro);
  font-weight: 600;
  line-height: 1;
  letter-spacing: 0.01em;
  flex: none;
}

/* 标题：真按钮（打开详情） */
.wi-title {
  display: block;
  width: 100%;
  margin: var(--pm-gap-10) 0 0;
  padding: 0;
  border: 0;
  background: none;
  font-family: inherit;
  font-size: var(--pm-text-title);
  font-weight: 600;
  line-height: 1.4;
  color: var(--pm-ink);
  text-align: left;
  word-break: break-word;
  cursor: pointer;
  transition: color var(--pm-dur) var(--pm-ease);
}
.wi-title:hover {
  color: var(--pm-accent);
}

/* meta 行：负责人在左，日期贴右 */
.wi-meta {
  margin-top: var(--pm-gap-12);
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  min-height: 20px;
  min-width: 0;
}
.wi-assignee {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 0 1 auto;
}
.wi-face {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 0;
  background: var(--pm-layer);
  display: grid;
  place-items: center;
  font-size: var(--pm-text-micro);
  font-weight: 600;
  line-height: 1;
  color: var(--pm-ink-soft);
  font-style: normal;
  flex: none;
}
.wi-assignee-name {
  flex: 0 1 auto;
  min-width: 0;
  font-size: var(--pm-text-caption);
  line-height: 1.5;
  color: var(--pm-ink-faint);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 96px;
}
.wi-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: var(--pm-text-caption);
  font-weight: 450;
  line-height: 1.5;
  color: var(--pm-ink-ghost);
  white-space: nowrap;
}
.wi-chip-project {
  display: inline-block;
  flex: 1 1 0;
  min-width: 0;
  max-width: 116px;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: bottom;
}
.wi-chip-date {
  margin-left: auto;
  flex: none;
  font-variant-numeric: tabular-nums;
}
.wi-chip svg {
  display: block;
  flex: none;
}
.wi-unassigned {
  color: var(--pm-ink-ghost);
}

/* 内联错误 */
.wi-error {
  margin: var(--pm-gap-10) 0 0;
  padding: 6px 8px;
  border-radius: var(--pm-radius);
  background: var(--pm-tag-error-bg);
  font-size: var(--pm-text-caption);
  line-height: 1.45;
  color: var(--pm-tag-error-fg);
}

/* 动作区：顶部发丝线，按钮靠右 */
.wi-actions {
  margin-top: var(--pm-gap-12);
  padding-top: var(--pm-gap-10);
  border-top: 1px solid var(--pm-line);
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--pm-gap-4);
  min-height: 28px;
}
.wi-actions :deep(.n-button) {
  font-size: var(--pm-text-caption);
  font-weight: 500;
}
</style>
