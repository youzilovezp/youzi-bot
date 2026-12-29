<template>
  <!-- 看板卡片：白底圆角，标题 + 一行事实（负责人 / 日期 / 来源）。
       状态由所在列承载，卡上不再重复状态名。
       动作区常驻可见（不 hover 才浮出，触屏点不到）：它也是拖拽之外的可达路径
       （WCAG 2.5.7 —— 拖拽不能是唯一入口）。
       「不通过」是退回那一步（tone='default'）：单独标成 danger，且不直接执行——
       它要写打回原因、要提醒重开次数会 +1，所以发给父级开确认弹窗。 -->
  <article
    class="bl-card pm-spotlight pm-glow-edge"
    :class="{ 'bl-card--pending': pending }"
    :data-fid="item.id"
    :data-status="item.status"
    :aria-busy="pending ? 'true' : undefined"
    role="group"
    :aria-label="cardLabel"
    @pointermove="onPointerMove"
  >
    <div class="bl-card-head">
      <span class="bl-card-code">{{ shortCode }}</span>
      <span v-if="item.severity" class="bl-tag" :class="severityClass" :title="severityHint(item.severity)">
        {{ item.severity }}
      </span>
      <span v-if="reopenCount > 0" class="bl-tag bl-tag--danger" :title="REOPEN_COUNT_HELP">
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
      <span v-else class="bl-card-chip">未指派</span>

      <span v-if="item.created_at" class="bl-card-chip">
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

      <span v-if="item.source" class="bl-card-chip">{{ item.source }}</span>

      <span
        v-if="showProject && item.project_name"
        class="bl-tag bl-tag--project"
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
      <UndoButton :item="item" quaternary :disabled="pending" @undo="emit('undo', item)" />
      <span v-if="!actions.length" class="bl-card-note">{{ terminalNote(item.status) }}</span>
    </div>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import { formatDateCompact } from '../../utils/format.js'
import { severityHint, REOPEN_COUNT_HELP } from '../../terms.js'
import { actionsFor, isRejectAction, terminalNote } from '../../followUpState.js'
import { useSpotlight } from '../../composables/useSpotlight.js'
import UndoButton from '../UndoButton.vue'

/** 聚光与描边辉光的指针位置（写 CSS 变量，样式本身在 primitives.css） */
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

const severityClass = computed(() => {
  const lv = String(props.item.severity || '').toLowerCase()
  return ['p0', 'p1', 'p2', 'p3'].includes(lv) ? `bl-tag--${lv}` : 'bl-tag--p3'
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
