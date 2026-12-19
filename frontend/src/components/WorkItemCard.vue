<template>
  <!-- 工作项卡片：把 taste/plane 画布的签名件（signature + layout 两个 piece）搬进前端。
       画布的值与规则是唯一依据：
         - 卡片白底、1px #ebeced 发丝线、圆角 8、内边距 12
         - 标识行：22px 圆角方块图标 + 12px/500 灰色编号
         - 标题：14px/22 500
         - meta 行：优先级条 / 状态虚线圈 / 日历 + 日期 / 负责人头像
       状态与严重度只由小圆点承载，颜色不铺面（画布规则：唯一强调色只给主操作）。
       负责人头像只用首字，不铺底色（底色分不清人，还会暗示「颜色 = 身份」）。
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
      <span class="wi-glyph" :class="`pm-src--${sourceKey}`" aria-hidden="true">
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

      <!-- 负责人头像：纯首字，不铺底色。
           底色本来靠「名字散列 → 6 色」，但 22px 的淡色圆点上两色几乎分不开
           （现有 6 色里青↔蓝距离 0.41、橙↔米 0.43），5 个人以上必然重复；
           而首字的区分力强得多（两个随机人首字相同的概率只有 1%）。
           底色还会误导——暗示「颜色 = 身份」，实际它并不承载这个信息。
           Plane 自己靠真人照片区分人；我们没有头像字段，首字是最强的载体。 -->
      <span v-if="item.assignee_name" class="wi-faces">
        <i class="wi-face" :title="item.assignee_name">{{ avatarInitial(item.assignee_name) }}</i>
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
 * 用工单 id 前 8 位（去掉连字符）代替，短、唯一、灰、不抢标题。
 */
const shortId = computed(() => String(props.item.id || '').replace(/-/g, '').slice(0, 8))

/**
 * 来源 → CSS 类后缀。颜色在 plane.css 的 --pm-src-* token 里，
 * JS 这边不写色值——之前这里硬编码了 8 个十六进制，改 CSS 不会改 JS。
 * 未知来源归到「日常」。
 */
const sourceKey = computed(() => {
  const known = { 验收打回: 'reject', 日常: 'daily', 线上: 'live', 客户: 'client' }
  return known[props.item.source] || 'daily'
})

/** 头像首字：中文取姓的第一个字，英文取首字母 */
function avatarInitial(name) {
  return String(name || '?').trim().charAt(0)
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

/* 头像：纯首字，不铺底色。
   底色原本靠名字散列到 6 个淡色，但 22px 圆点上两色几乎分不开，
   5 个人以上必然重复；首字的区分力强得多（两个随机人首字相同的概率 1%）。
   去掉底色后不再暗示「颜色 = 身份」——那个信息本来就不成立。 */
.wi-faces {
  display: flex;
  margin-left: auto;
}
.wi-face {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  /* 2px 与画布 .faces i 一致（content-box：总外径 26）。 */
  border: 2px solid var(--pm-line-strong);
  background: var(--pm-layer);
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
