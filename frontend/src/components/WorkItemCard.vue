<template>
  <!-- 工作项卡片：把 taste/plane 画布的签名件（signature + layout 两个 piece）搬进前端。
       画布的值与规则是唯一依据：
         - 卡片白底、1px #ebeced 发丝线、圆角 8、内边距 12
         - 标识行：22px 圆角方块图标 + 12px/500 灰色编号
         - 标题：14px/22 500
         - meta 行：优先级条 / 状态虚线圈 / 日历 + 日期 / 负责人头像
       状态与严重度只由小圆点承载，颜色不铺面（画布规则：唯一强调色只给主操作）。
       责任归属（研发/需求/环境/第三方）没有对应图形语义，不硬凑图标。 -->
  <div
    class="wi-card card"
    :class="{ 'card-pending': pending, 'card-chosen': chosen }"
    :data-fid="item.id"
    :data-status="item.status"
    :aria-busy="pending ? 'true' : undefined"
    role="button"
    tabindex="0"
    @click="onClick"
    @keydown.enter.prevent="emit('open', item)"
    @keydown.space.prevent="emit('open', item)"
  >
    <div class="wi-head">
      <span class="wi-glyph" :style="glyphStyle" aria-hidden="true">
        <svg viewBox="0 0 16 16" width="14" height="14">
          <path
            d="M8 1.6 13.6 4.4v6.1L8 13.3 2.4 10.5V4.4z"
            fill="none"
            stroke="currentColor"
            stroke-width="1.3"
            stroke-linejoin="round"
          />
          <path
            d="M2.4 4.4 8 7.2l5.6-2.8M8 7.2v6.1"
            fill="none"
            stroke="currentColor"
            stroke-width="1.3"
            stroke-linejoin="round"
          />
        </svg>
      </span>
      <span class="wi-id">{{ shortId }}</span>
    </div>

    <p class="wi-title card-title">{{ item.title }}</p>

    <div class="wi-meta">
      <!-- 优先级：三根递增的条，色只落在条上 -->
      <span class="wi-chip" :title="`优先级 ${item.priority || item.severity || '—'}`">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          <rect x="3" y="9" width="2.6" height="4" rx="1" fill="currentColor" />
          <rect x="7.2" y="6" width="2.6" height="7" rx="1" fill="currentColor" />
          <rect x="11.4" y="3" width="2.6" height="10" rx="1" fill="currentColor" />
        </svg>
        <span class="wi-sr">优先级 {{ item.priority || item.severity || '—' }}</span>
      </span>

      <!-- 状态：虚线圈，与画布 column-header 的状态标记一致 -->
      <span class="wi-chip">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          <circle
            cx="8"
            cy="8"
            r="5.25"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
            stroke-dasharray="1.6 1.7"
          />
        </svg>
        {{ item.status }}
      </span>

      <!-- 严重度：只由小圆点承载 -->
      <span class="wi-chip">
        <span class="pm-dot" :class="`pm-dot--${item.severity || 'P3'}`" />
        {{ item.severity || '—' }}
      </span>

      <!-- 创建日期：画布签名件里是日历 + 日期 -->
      <span v-if="item.created_at" class="wi-chip">
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          <rect
            x="2.5"
            y="3"
            width="11"
            height="10.5"
            rx="1.5"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
          />
          <path
            d="M5 1.8v2.4M11 1.8v2.4M2.5 6.5h11"
            fill="none"
            stroke="currentColor"
            stroke-width="1.4"
            stroke-linecap="round"
          />
        </svg>
        {{ formatDate(item.created_at) }}
      </span>

      <!-- 负责人头像 -->
      <span v-if="item.assignee_name" class="wi-faces">
        <i class="wi-face" :style="{ background: avatarColor(item.assignee_name) }">
          {{ avatarInitial(item.assignee_name) }}
        </i>
      </span>
    </div>

    <!-- 动作区：点它不触发卡片本身（卡片点击 = 打开详情） -->
    <div class="wi-actions" @click.stop>
      <slot name="actions" />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { formatDate } from '../utils/format.js'

const props = defineProps({
  /** 工单对象（列表接口的形状） */
  item: { type: Object, required: true },
  /** 乐观更新中：降低对比度并禁止交互 */
  pending: { type: Boolean, default: false },
  /** 拖拽中（vuedraggable 的 chosen-class） */
  chosen: { type: Boolean, default: false },
})
const emit = defineEmits(['open'])

/**
 * 编号：画布上是 "ENA 14" / "PRO 51" 这种短码，本项目没有短码字段，
 * 用工单 id 前 8 位（去掉连字符）代替 —— 短、唯一、灰、不抢标题。
 */
const shortId = computed(() => String(props.item.id || '').replace(/-/g, '').slice(0, 8))

/** 图标底色：淡色方块 + 同色系图标，按来源轻微区分 */
const glyphStyle = computed(() => {
  const bySource = {
    验收打回: { bg: '#f4ecdc', fg: '#a2601f' },
    日常: { bg: '#e2f0f1', fg: '#2f6f78' },
    线上: { bg: '#e7eefb', fg: '#3a5fa8' },
    客户: { bg: '#f3e6ee', fg: '#8c4a6b' },
  }
  const c = bySource[props.item.source] || bySource['日常']
  return { background: c.bg, color: c.fg }
})

/** 头像首字：中文取姓的第一个字，英文取首字母 */
function avatarInitial(name) {
  return String(name || '?').trim().charAt(0)
}

/** 头像底色：由名字散列到一组淡色，保证同一个人颜色稳定 */
function avatarColor(name) {
  const palette = ['#cfe4e9', '#f3e1d0', '#dde6d4', '#e6dcee', '#f0e0d8', '#d4e4ee']
  let h = 0
  for (const ch of String(name || '')) h = (h * 31 + ch.codePointAt(0)) % palette.length
  return palette[h]
}

function onClick(e) {
  // 点了动作区（改状态/撤销）不打开详情
  if (e?.target?.closest('.wi-actions')) return
  emit('open', props.item)
}
</script>

<style scoped>
.wi-card {
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
  padding: 12px;
  cursor: grab;
  transition: border-color var(--pm-dur) var(--pm-ease);
}
.wi-card:hover {
  border-color: var(--pm-line-strong);
}
.wi-card:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.wi-card--chosen,
.card-chosen {
  cursor: grabbing;
  border-color: var(--pm-accent);
}
.wi-card--pending,
.card-pending {
  opacity: 0.6;
  pointer-events: none;
}

/* 标识行 */
.wi-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.wi-glyph {
  width: 22px;
  height: 22px;
  border-radius: 4px;
  display: grid;
  place-items: center;
  flex: none;
}
.wi-glyph svg {
  display: block;
}
.wi-id {
  font-size: var(--pm-text-caption);
  font-weight: 500;
  line-height: 14px;
  color: var(--pm-ink-ghost);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 标题 */
.wi-title {
  margin: 12px 0 0;
  font-size: var(--pm-text-title);
  font-weight: 500;
  line-height: 22px;
  color: var(--pm-ink);
  word-break: break-word;
}

/* meta 行 */
.wi-meta {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.wi-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--pm-text-body);
  font-weight: 450;
  line-height: 20px;
  color: var(--pm-ink-faint);
  white-space: nowrap;
}
.wi-chip svg {
  display: block;
  flex: none;
}
.wi-sr {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* 头像 */
.wi-faces {
  display: flex;
  margin-left: auto;
}
.wi-face {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 2px solid var(--pm-ground);
  display: grid;
  place-items: center;
  font-size: var(--pm-text-micro);
  font-weight: 500;
  line-height: 1;
  color: var(--pm-ink-soft);
  font-style: normal;
}

/* 动作区 */
.wi-actions {
  margin-top: 10px;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  min-height: 24px;
}
</style>
