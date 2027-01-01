<script setup>
/**
 * 日期选择器（Reka Popover + Calendar）。
 *
 * **值语义与旧 n-date-picker 保持一致**（这是调用方的硬契约，不能改）：
 *   - `mode="date"` + `v-model:formatted` → 字符串 'yyyy-MM-dd' 或 null
 *     （OverviewTab 的里程碑用它，提交前还会判 `typeof === 'number'` 兜底）；
 *   - `mode="date"` / `mode="datetime"` + `v-model` → **毫秒时间戳**或 null
 *     （FollowUpModal 的截止日期、CorrectFollowUpModal 的修复/验收时间）。
 *
 * 时区：一律按**本地时区**解释（`getLocalTimeZone()`）。截止日期的语义是
 * 「这一天过完才算逾期」，用 UTC 会让北京时间当天早上 8 点就逾期。
 */
import { computed, ref, useTemplateRef, watch, watchEffect } from 'vue'
import {
  CalendarCell,
  CalendarCellTrigger,
  CalendarGrid,
  CalendarGridBody,
  CalendarGridHead,
  CalendarGridRow,
  CalendarHeadCell,
  CalendarHeader,
  CalendarHeading,
  CalendarNext,
  CalendarPrev,
  CalendarRoot,
  PopoverContent,
  PopoverPortal,
  PopoverRoot,
  PopoverTrigger,
} from 'reka-ui'
import {
  CalendarDate,
  CalendarDateTime,
  getLocalTimeZone,
  parseDate,
  parseDateTime,
  toCalendarDate,
  toCalendarDateTime,
} from '@internationalized/date'
import { Calendar, ChevronLeft, ChevronRight, LucideX } from '@lucide/vue'
import { cn } from './cn.js'

const props = defineProps({
  /** date / datetime */
  mode: { type: String, default: 'date' },
  /** 毫秒时间戳（v-model 用） */
  modelValue: { type: Number, default: null },
  /** 'yyyy-MM-dd' 字符串（v-model:formatted 用） */
  formattedValue: { type: String, default: null },
  placeholder: { type: String, default: '选择日期' },
  ariaLabel: { type: String, default: undefined },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  clearable: { type: Boolean, default: false },
  /** 展示格式：date → 2026-12-30；datetime → 2026-12-30 14:30 */
  format: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue', 'update:formattedValue', 'change'])

const open = ref(false)

/**
 * 浮层的碰撞边界。
 *
 * 浮层默认 portal 到 body，Reka 的 available-width 会按**视口**算 ——
 * 在弹窗里就是整个屏幕的宽，于是日历面板被撑满视口（真发生过）。
 * 挂在弹窗里时把边界换成弹窗本体：面板按弹窗内的可用宽度算宽，
 * 也会被推回弹窗边界内，不再伸到弹窗外面去。
 *
 * 用 computed 而非 ref：弹窗是 v-if 渲染的，开合之间元素会换，
 * 每次打开时重新找一次最近的 .yz-modal。
 */
const triggerRef = useTemplateRef('triggerEl')

/**
 * 弹窗本体（最近的 .yz-modal）。挂在弹窗里时，日历要 teleport 到它里面，
 * 而不是 portal 到 body —— 否则浮层是 fixed 的，会盖住弹窗的标题和字段。
 * 弹窗自己有 transform，是 absolute 后代的包含块，所以传 absolute 策略即可
 * 让浮层按弹窗定位，而不是按视口。
 *
 * 用 .yz-date 这个真实 div 找弹窗，不要用 PopoverTrigger —— 那是组件实例，
 * $el 可能是注释节点，拿不到 closest()。
 */
const modalHost = computed(() => {
  const el = triggerRef.value
  return el?.closest?.('.yz-modal') ?? null
})

// 标题高度只有布局完才知道，量出来给 CSS 用（面板要往下挪，别压标题）。
// 放在 watchEffect 里而不是 computed 里 —— computed 是纯计算，不该有副作用。
watchEffect(() => {
  const host = modalHost.value
  if (!host) return
  const head = host.querySelector('.yz-modal__head')
  const headH = head ? Math.round(head.getBoundingClientRect().height) : 0
  host.style.setProperty('--yz-modal-head-h', `${headH}px`)
})

/**
 * 碰撞边界。
 *
 * 用弹窗本体（面板 teleport 进去的那个容器）—— 必须是面板**实际所在的
 * 裁剪链**上，floating 才认；用里面的内容区反而会回退到视口。
 *
 * 面板高度不由 size middleware 说了算：它会按边界把面板压扁，日历最后一行
 * 日格被裁半截。高度改由 --yz-date-panel-max-h 限（见下面 panelStyle），
 * 超出部分让日历网格自己滚。
 */
const collisionBoundary = computed(() => {
  return modalHost.value || undefined
})

/**
 * 碰撞内缩。
 *
 * 只在底部留一点余量：面板往下展开时别贴着弹窗底边。
 * 顶部不内缩 —— 那会让 floating 认为「上方放不下」而把面板留在下方，
 * 反而更糟（内层小弹窗里 datetime 面板会直接掉出弹窗底边）。
 * 「不压标题」由 CSS 里的 margin-top 负责（把面板往下挪），不靠边界内缩。
 */
const collisionPadding = computed(() => {
  const host = modalHost.value
  if (!host) return 0
  return { top: 0, bottom: 8, left: 0, right: 0 }
})

/**
 * 面板限高（挂弹窗里时）。
 *
 * 挂在弹窗里时，面板不能高于弹窗（否则伸出弹窗底边），也不能把日历裁掉半截。
 * 限高取「触发器到弹窗上下边界里更近的那条」—— 面板总在触发器一侧展开，
 * 按更近的那条算，两种展开方向都不会伸出弹窗。
 *
 * 百分比（max-height: 100%）在这里没用：面板的包含块（wrapper）高度由内容
 * 决定，百分比解析不出来，所以直接算出像素值。
 *
 * 走 CSS 变量而不是直接写 style.maxHeight：Reka 的 size middleware 会写
 * inline max-height，直接写会被它盖掉；CSS 里那条规则带 !important，
 * 用变量把值传进去才压得住。
 */
const panelStyle = computed(() => {
  const host = modalHost.value
  const el = triggerRef.value
  if (!host || !el) return undefined
  const hr = host.getBoundingClientRect()
  const tr = el.getBoundingClientRect()
  // 触发器在弹窗里的位置决定了面板往哪边展开
  const below = hr.bottom - tr.bottom
  const above = tr.top - hr.top
  const avail = Math.min(below, above) - 8
  return { '--yz-date-panel-max-h': `${Math.max(140, Math.floor(avail))}px` }
})

const tz = getLocalTimeZone()
const isDateTime = computed(() => props.mode === 'datetime')

function pad(n) {
  return String(n).padStart(2, '0')
}

/** 时间戳 → 本地 CalendarDate / CalendarDateTime */
function tsToCalendar(ts) {
  if (ts == null) return undefined
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return undefined
  const base = new CalendarDate(d.getFullYear(), d.getMonth() + 1, d.getDate())
  return isDateTime.value
    ? new CalendarDateTime(d.getFullYear(), d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes())
    : base
}

/** CalendarDate/DateTime → 本地时间戳（当天 00:00:00；datetime 带时分） */
function calendarToTs(v) {
  if (!v) return null
  const d = v instanceof CalendarDateTime || typeof v.hour === 'number'
    ? new Date(v.year, v.month - 1, v.day, v.hour ?? 0, v.minute ?? 0, 0, 0)
    : new Date(v.year, v.month - 1, v.day, 0, 0, 0, 0)
  return d.getTime()
}

/** 当前值（内部统一用 CalendarDate） */
const calendarValue = computed(() => {
  if (props.formattedValue) {
    try {
      const parsed = isDateTime.value
        ? parseDateTime(props.formattedValue)
        : parseDate(props.formattedValue)
      return parsed
    } catch {
      return undefined
    }
  }
  return tsToCalendar(props.modelValue)
})

/** 触发器上显示的文字 */
const displayText = computed(() => {
  const v = calendarValue.value
  if (!v) return ''
  if (props.format === 'yyyy-MM-dd HH:mm' || isDateTime.value) {
    return `${v.year}-${pad(v.month)}-${pad(v.day)} ${pad(v.hour ?? 0)}:${pad(v.minute ?? 0)}`
  }
  return `${v.year}-${pad(v.month)}-${pad(v.day)}`
})

function onSelect(v) {
  if (!v) {
    emit('update:modelValue', null)
    emit('update:formattedValue', null)
    emit('change', null)
    return
  }
  const normalized = isDateTime.value
    ? toCalendarDateTime(v)
    : toCalendarDate(v)
  const ts = calendarToTs(normalized)
  emit('update:modelValue', ts)
  const formatted = isDateTime.value
    ? `${normalized.year}-${pad(normalized.month)}-${pad(normalized.day)} ${pad(normalized.hour ?? 0)}:${pad(normalized.minute ?? 0)}`
    : `${normalized.year}-${pad(normalized.month)}-${pad(normalized.day)}`
  emit('update:formattedValue', formatted)
  emit('change', ts)
  if (!isDateTime.value) open.value = false
}

/** datetime 的时分：跟随选中日期 */
const hour = ref(0)
const minute = ref(0)
watch(
  calendarValue,
  (v) => {
    hour.value = v && typeof v.hour === 'number' ? v.hour : 0
    minute.value = v && typeof v.minute === 'number' ? v.minute : 0
  },
  { immediate: true }
)

function applyTime() {
  const base = calendarValue.value
  if (!base) return
  const dt = new CalendarDateTime(base.year, base.month, base.day, hour.value, minute.value)
  onSelect(dt)
  open.value = false
}

function clear() {
  onSelect(null)
  open.value = false
}

const triggerClass = computed(() => cn('yz-date__trigger', props.disabled && 'yz-date__trigger--disabled'))
</script>

<template>
  <PopoverRoot v-model:open="open">
    <!-- 清除按钮必须是 PopoverTrigger 的兄弟：触发器本身是 <button>，
         <button> 里嵌 <button> 是非法 HTML，浏览器会把内层提前闭合，
         清除按钮跑到触发器外面、点击还会连带打开面板。 -->
    <div class="yz-date" ref="triggerEl">
      <PopoverTrigger
        :class="triggerClass"
        :disabled="disabled || loading"
        :aria-label="ariaLabel"
      >
        <Calendar class="yz-date__icon" :size="14" aria-hidden="true" />
        <span :class="cn('yz-date__text', !displayText && 'yz-date__text--placeholder')">
          {{ displayText || placeholder }}
        </span>
      </PopoverTrigger>
      <button
        v-if="clearable && displayText"
        type="button"
        class="yz-select__clear"
        :aria-label="`清除${ariaLabel || '日期'}`"
        @click="clear"
      >
        <LucideX :size="13" aria-hidden="true" />
      </button>
    </div>

    <!-- 挂在弹窗里时 teleport 到弹窗本体：浮层用 absolute 策略就能按弹窗
         定位并被弹窗的 overflow 裁住，不会盖住标题和字段，也不伸出弹窗外。
         不在弹窗里（页面上的日期选择器）照旧 portal 到 body，用 fixed。 -->
    <PopoverPortal :to="modalHost ?? undefined">
      <PopoverContent
        class="yz-pop yz-date__pop"
        :side-offset="6"
        align="start"
        :collision-boundary="collisionBoundary"
        :collision-padding="collisionPadding"
        :position-strategy="modalHost ? 'absolute' : 'fixed'"
        :style="panelStyle"
      >
        <CalendarRoot
          :model-value="calendarValue"
          :locale="'zh-CN'"
          :week-starts-on="1"
          :fixed-weeks="true"
          class="yz-cal"
          @update:model-value="onSelect"
        >
          <template #default="{ grid, weekDays }">
            <CalendarHeader class="yz-cal__head">
              <CalendarPrev class="yz-cal__nav" aria-label="上一月">
                <ChevronLeft :size="15" aria-hidden="true" />
              </CalendarPrev>
              <CalendarHeading class="yz-cal__heading" />
              <CalendarNext class="yz-cal__nav" aria-label="下一月">
                <ChevronRight :size="15" aria-hidden="true" />
              </CalendarNext>
            </CalendarHeader>

            <CalendarGrid v-for="month in grid" :key="month.value.toString()" class="yz-cal__grid">
              <CalendarGridHead>
                <CalendarGridRow>
                  <CalendarHeadCell v-for="day in weekDays" :key="day" class="yz-cal__weekday">
                    {{ day }}
                  </CalendarHeadCell>
                </CalendarGridRow>
              </CalendarGridHead>
              <CalendarGridBody>
                <CalendarGridRow v-for="(week, wi) in month.rows" :key="wi" class="yz-cal__row">
                  <CalendarCell v-for="date in week" :key="date.toString()" :date="date" class="yz-cal__cell">
                    <CalendarCellTrigger :day="date" :month="month.value" class="yz-cal__day">
                      {{ date.day }}
                    </CalendarCellTrigger>
                  </CalendarCell>
                </CalendarGridRow>
              </CalendarGridBody>
            </CalendarGrid>
          </template>
        </CalendarRoot>

        <div v-if="isDateTime" class="yz-date__time">
          <label class="yz-date__time-label">
            时间
            <input
              v-model.number="hour"
              type="number"
              min="0"
              max="23"
              class="yz-date__time-input"
              aria-label="小时"
            />
          </label>
          <span aria-hidden="true">:</span>
          <label class="yz-date__time-label">
            <input
              v-model.number="minute"
              type="number"
              min="0"
              max="59"
              class="yz-date__time-input"
              aria-label="分钟"
            />
          </label>
          <button type="button" class="yz-date__time-apply" @click="applyTime">确定</button>
        </div>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
