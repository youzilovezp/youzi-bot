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
import { computed, ref, watch } from 'vue'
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
    <div class="yz-date">
      <PopoverTrigger :class="triggerClass" :disabled="disabled || loading" :aria-label="ariaLabel">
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

    <PopoverPortal>
      <PopoverContent class="yz-pop yz-date__pop" :side-offset="6" align="start">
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
