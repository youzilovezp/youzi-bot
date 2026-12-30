<template>
  <!-- 看板卡片：card 表面（比所在列亮一档）+ 一行事实（负责人 / 日期 / 来源）。
       状态由所在列承载，卡上不再重复状态名；左缘那道状态脊线给出「扫一列看出分布」的线索。
       动作区常驻可见（不 hover 才浮出，触屏点不到）：它也是拖拽之外的可达路径
       （WCAG 2.5.7 —— 拖拽不能是唯一入口）。
       「不通过」是退回那一步（tone='default'）：单独标成 danger，且不直接执行——
       它要写打回原因、要提醒重开次数会 +1，所以发给父级开确认弹窗。 -->
  <article
    class="bl-card yz-spotlight yz-glow-edge"
    :class="{ 'bl-card--pending': pending }"
    :data-fid="item.id"
    :data-status="item.status"
    :aria-busy="pending ? 'true' : undefined"
    role="group"
    :aria-label="cardLabel"
    @pointermove="onPointerMove"
  >
    <!-- 状态脊线必须是**真实元素**：.yz-spotlight 已经占用了 ::before、
         .yz-glow-edge 占了 ::after（两者都是 app.css 的原语，不能改），
         脊线写在这两个伪元素上会把聚光或描边辉光整片顶掉。 -->
    <i class="bl-card-spine" aria-hidden="true"></i>

    <div class="bl-card-head">
      <span class="bl-card-code">{{ shortCode }}</span>
      <span v-if="item.severity" class="yz-pill" :class="`yz-pill--${severityKey}`" :title="severityHint(item.severity)">
        {{ item.severity }}
      </span>
      <span v-if="reopenCount > 0" class="yz-pill bl-pill--danger" :title="REOPEN_COUNT_HELP">
        重开 {{ reopenCount }} 次
      </span>
    </div>

    <button type="button" class="bl-card-title" @click="emit('open', item)">
      {{ item.title }}
    </button>

    <div class="bl-card-meta">
      <span v-if="item.assignee_name" class="bl-card-chip">
        <i class="bl-face" aria-hidden="true">{{ avatarInitial(item.assignee_name) }}</i>
        <span class="bl-chip-text">{{ item.assignee_name }}</span>
      </span>
      <span v-else class="bl-card-chip bl-card-chip--ghost">未指派</span>

      <span v-if="item.created_at" class="bl-card-chip">
        <Calendar :size="13" aria-hidden="true" />
        {{ formatDateCompact(item.created_at) }}
      </span>

      <span v-if="item.source" class="bl-card-chip">{{ item.source }}</span>

      <span
        v-if="showProject && item.project_name"
        class="yz-pill yz-pill--plain bl-tag--project"
        :title="item.project_name"
      >
        {{ item.project_name }}
      </span>
    </div>

    <!-- 缺陷入口：卡片就是需求，所以这条卡片下的缺陷就是「这个需求目前有哪些缺陷」。
         点它跳到缺陷页并自动按这条需求筛选（待处理 / 处理中 / 已关闭一目了然）。 -->
    <button
      v-if="defectCount > 0"
      type="button"
      class="bl-card-defects"
      :aria-label="`看这条需求的 ${defectCount} 条缺陷`"
      :title="defectHint"
      @click.stop="emit('defects', item)"
    >
      <span class="bl-defect-dot" aria-hidden="true" />
      缺陷 {{ defectCount }}
    </button>

    <p v-if="error" class="bl-card-error" role="alert">{{ error }}</p>

    <div class="bl-card-actions" @click.stop>
      <button
        v-for="a in actions"
        :key="a.key"
        type="button"
        class="bl-card-act"
        :class="{ 'bl-card-act--danger': isRejectAction(a) }"
        :disabled="pending"
        @click="onAction(a)"
      >
        {{ a.label }}
      </button>
      <UndoButton :item="item" :disabled="pending" @undo="emit('undo', item)" />
      <span v-if="!actions.length" class="bl-card-note">{{ terminalNote(item.status) }}</span>
    </div>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import { Calendar } from '@lucide/vue'
import { formatDateCompact } from '../../utils/format.js'
import { severityHint, REOPEN_COUNT_HELP } from '../../terms.js'
import { actionsFor, isRejectAction, terminalNote } from '../../followUpState.js'
import { useSpotlight } from '../../composables/useSpotlight.js'
import UndoButton from '../UndoButton.vue'

/** 聚光与描边辉光的指针位置（写 CSS 变量，样式本身在 app.css 的 .yz-spotlight / .yz-glow-edge） */
const { onPointerMove } = useSpotlight()

const props = defineProps({
  /** 工单对象（/api/follow-ups 的形状） */
  item: { type: Object, required: true },
  /** 命令在途：降低对比度并禁用动作按钮 */
  pending: { type: Boolean, default: false },
  /** 命令失败时贴在卡上的错误文案 */
  error: { type: String, default: '' },
  /** 跨项目看板里要露出所属项目；单项目看板里它是冗余的 */
  showProject: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'advance', 'reject', 'undo', 'defects'])

const shortCode = computed(() => {
  const code = String(props.item.code || '').trim()
  if (code) return code
  return String(props.item.id || '').replace(/-/g, '').slice(0, 8)
})

/** 这条需求下的缺陷数（卡片就是需求，所以它就是「这个需求有多少缺陷」） */
const defectCount = computed(() => Number(props.item.defect_count || 0))

/** 提示里写清楚各状态的条数：待处理 / 处理中 / 已关闭 */
const defectHint = computed(() => {
  const b = props.item.defect_breakdown || {}
  const parts = []
  if (b['待处理']) parts.push(`待处理 ${b['待处理']}`)
  if (b['处理中']) parts.push(`处理中 ${b['处理中']}`)
  if (b['已关闭']) parts.push(`已关闭 ${b['已关闭']}`)
  return parts.length ? parts.join(' · ') : `共 ${defectCount.value} 条缺陷`
})

/** 严重度药丸的变体键：app.css 的 .yz-pill--P0..P3 已经按状态色给好了四种语义 */
const severityKey = computed(() => {
  const lv = String(props.item.severity || '').toUpperCase()
  return ['P0', 'P1', 'P2', 'P3'].includes(lv) ? lv : 'P3'
})

const reopenCount = computed(() => Number(props.item.reopen_count || 0))

/** 键盘可达的推进动作（与表格 / 弹窗共用一份状态机） */
const actions = computed(() => actionsFor(props.item).primary)

/** 打回那一步交给父级开确认弹窗（要写原因）；其余直接推进 */
function onAction(a) {
  if (isRejectAction(a)) emit('reject', props.item)
  else emit('advance', props.item, a.target)
}

const cardLabel = computed(() => {
  const parts = [shortCode.value, props.item.title, props.item.status]
  return parts.filter(Boolean).join(' · ')
})

function avatarInitial(name) {
  return String(name || '').trim().charAt(0) || '·'
}
</script>

<style scoped>
/* 卡片：数据表面，不透明。压在列上靠底色更亮一档分层，静止时不靠阴影堆叠；
   阴影只在 hover（连同聚光与描边辉光一起）出现 —— 光感是状态，不是常态。 */
.bl-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 0.75rem 0.75rem 0.75rem 0.875rem;
  background-color: var(--yz-card);
  /* 悬停时透出一点品牌色晕：用 background-image 叠加，不占伪元素 ——
     .yz-spotlight 占了 ::before、.yz-glow-edge 占了 ::after，
     品牌色晕再占一个就会把描边辉光顶掉。
     卡仍是实色底（数据表面不透明），色晕只是最上面一层很淡的渐变。 */
  background-image: radial-gradient(
    120% 90% at 0% 0%,
    var(--yz-glow) 0%,
    transparent 58%
  );
  background-repeat: no-repeat;
  background-size: 100% 100%;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  transition:
    border-color var(--yz-dur) var(--yz-ease),
    box-shadow var(--yz-dur) var(--yz-ease),
    transform var(--yz-dur) var(--yz-ease),
    opacity var(--yz-dur) var(--yz-ease);
}
.bl-card:hover {
  border-color: var(--yz-line-strong);
  box-shadow: var(--yz-shadow-card-hover);
  transform: translateY(-2px);
}
.bl-card--pending {
  opacity: 0.65;
}
/* 拖拽中的占位与被抓住的那一张（SortableJS 加的 class） */
.bl-card--ghost {
  opacity: 0.4;
}
.bl-card--chosen {
  box-shadow: var(--yz-shadow-popover);
  transform: scale(1.02);
}

/* 状态脊线：卡片左缘 3px 竖色，上下渐隐、圆角收口（不是一根硬竖条）。
 * 状态原来只有列头的文字，扫一列卡片看不出分布；这道脊线让它一眼可辨，
 * 且不铺大面。用绝对定位的子元素而不是 border-left：后者会把卡片内容整体右移。 */
.bl-card-spine {
  position: absolute;
  left: 0;
  top: 0.5rem;
  bottom: 0.5rem;
  width: 3px;
  border-radius: 0 3px 3px 0;
  pointer-events: none;
  background: linear-gradient(
    to bottom,
    transparent,
    var(--yz-state-idle) 22%,
    var(--yz-state-idle) 78%,
    transparent
  );
}
.bl-card[data-status='处理中'] > .bl-card-spine {
  background: linear-gradient(
    to bottom,
    transparent,
    var(--yz-state-active) 22%,
    var(--yz-state-active) 78%,
    transparent
  );
}
.bl-card[data-status='待确认'] > .bl-card-spine {
  background: linear-gradient(
    to bottom,
    transparent,
    var(--yz-state-pending) 22%,
    var(--yz-state-pending) 78%,
    transparent
  );
}
.bl-card[data-status='已关闭'] > .bl-card-spine {
  background: linear-gradient(
    to bottom,
    transparent,
    var(--yz-state-done) 22%,
    var(--yz-state-done) 78%,
    transparent
  );
}

.bl-card-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}

.bl-card-code {
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  font-variant-numeric: tabular-nums;
}

.bl-tag--project {
  max-width: 10rem;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 「重开 N 次」是返工信号：app.css 的 .yz-pill 只给状态 / 严重度配了变体，
 * 返工不在那四档里，这里自己取 danger 语义色（压 tint ≥5.6:1）。 */
.bl-pill--danger {
  color: var(--yz-pill-danger-fg);
  background: var(--yz-pill-danger-bg);
}

.bl-card-title {
  position: relative;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  font-weight: 600;
  line-height: 1.45;
  text-align: left;
  word-break: break-word;
  cursor: pointer;
  transition: color var(--yz-dur) var(--yz-ease);
}
.bl-card-title:hover {
  color: var(--yz-accent);
}
/* 命中区 ≥24×24（WCAG 2.5.8）：视觉高度保持紧凑，伪元素扩大可点范围 */
.bl-card-title::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: max(100%, 24px);
  height: max(100%, 26px);
  transform: translate(-50%, -50%);
}

.bl-card-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem 0.625rem;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}

.bl-card-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}
.bl-card-chip--ghost {
  color: var(--yz-ink-faint);
}

.bl-face {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: 50%;
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
  font-size: var(--yz-text-micro);
  font-style: normal;
  font-weight: 600;
}

.bl-chip-text {
  max-width: 10rem;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 缺陷入口：卡片就是需求，这个按钮就是「这条需求目前有哪些缺陷」的入口。
 * 它是个真按钮（能聚焦、能回车），不是装饰。 */
.bl-card-defects {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 0.25rem;
  height: 1.5rem;
  margin-top: 0.125rem;
  padding: 0 0.5rem;
  border: 1px solid var(--yz-warning-border);
  border-radius: var(--yz-radius-control);
  background: var(--yz-warning-tint);
  color: var(--yz-warning);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  cursor: pointer;
  transition: border-color var(--yz-dur) var(--yz-ease);
}
.bl-card-defects:hover {
  border-color: var(--yz-warning);
}
.bl-defect-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

/* 动作区常驻可见：触屏点不到 hover，鼠标用户也多一道心智负担 */
.bl-card-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  margin-top: 0.125rem;
}

.bl-card-act {
  display: inline-flex;
  align-items: center;
  height: 1.625rem;
  padding: 0 0.5rem;
  border: 1px solid var(--yz-line-strong);
  border-radius: var(--yz-radius-control);
  background: var(--yz-card);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    border-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.bl-card-act:hover:not(:disabled) {
  background: var(--yz-selection-bg);
  border-color: var(--yz-accent);
  color: var(--yz-selection-text);
}
/* 「不通过」是退回那一步：文字与描边用错误语义色 */
.bl-card-act--danger {
  color: var(--yz-danger-strong);
  border-color: var(--yz-danger-border);
}
.bl-card-act--danger:hover:not(:disabled) {
  background: var(--yz-danger-tint);
  border-color: var(--yz-danger);
  color: var(--yz-danger-strong);
}
.bl-card-act:disabled {
  opacity: 0.5;
  cursor: default;
}

.bl-card-note {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}

.bl-card-error {
  margin: 0;
  color: var(--yz-danger-strong);
  font-size: var(--yz-text-caption);
}
</style>
