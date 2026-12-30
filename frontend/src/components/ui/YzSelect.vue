<script setup>
/**
 * 下拉选择。
 *
 * 不可筛选走 Reka Select，可筛选走 Reka Combobox（它自带按文本过滤，
 * 用的是 @internationalized/date 的 useFilter —— 中文按 base sensitivity 匹配，
 * 「全部负责人」打「负责」能命中）。
 *
 * 值语义与旧 naive-ui n-select 保持一致：
 *   - 未选 = null；`clearable` 时可回到 null；
 *   - options 是 `{ label, value, disabled? }[]`（`disabled` 透传给
 *     SelectItem / ComboboxItem，选项照常显示但点不动 —— 用来表达
 *     「这里本来该有东西，现在没有」，不是把它从列表里删掉）；
 *   - Reka 的 SelectItem / ComboboxItem **禁止空字符串 value**（会抛错），
 *     所以 value 为 '' 的选项被映射成一个内部哨兵再还原。
 */
import { computed, ref } from 'vue'
import {
  ComboboxAnchor,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxItemIndicator,
  ComboboxPortal,
  ComboboxRoot,
  ComboboxViewport,
  SelectContent,
  SelectIcon,
  SelectItem,
  SelectItemIndicator,
  SelectItemText,
  SelectPortal,
  SelectRoot,
  SelectTrigger,
  SelectValue,
  SelectViewport,
} from 'reka-ui'
import { Check, ChevronDown, LucideX } from '@lucide/vue'
import { cn } from './cn.js'

const props = defineProps({
  modelValue: { type: [String, Number, Object, null], default: null },
  /** `{ label, value }[]` */
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  clearable: { type: Boolean, default: false },
  filterable: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  /** 可访问名：挂在触发器上（原生 combobox 角色，读屏播报得出是哪一项筛选） */
  ariaLabel: { type: String, default: undefined },
  /** sm / lg */
  size: { type: String, default: 'sm' },
})

const emit = defineEmits(['update:modelValue'])

/** 空字符串 value 的哨兵（Reka 禁止 ''） */
const EMPTY = '\u0000yz-empty'

const toInner = (v) => (v === '' ? EMPTY : v)
const toOuter = (v) => (v === EMPTY ? '' : v)

const innerValue = computed(() => toInner(props.modelValue))

function onChange(v) {
  emit('update:modelValue', toOuter(v))
}

/** 有选中值（空字符串 value 也算选中） */
const hasValue = computed(() => props.modelValue !== null && props.modelValue !== undefined)

/** 选中项的 label（触发器显示用） */
const selectedLabel = computed(() => {
  const hit = props.options.find((o) => o.value === props.modelValue)
  return hit ? String(hit.label) : ''
})

const triggerClass = computed(() =>
  cn(
    'yz-select__trigger',
    props.size === 'lg' && 'yz-select__trigger--lg',
    props.disabled && 'yz-select__trigger--disabled',
  )
)

/** 筛选框里的搜索词（Combobox 需要） */
const search = ref('')

/**
 * 输入框关闭时显示什么。
 * 不传 displayValue 时 Reka 显示的是**内部 value**（如项目 id），
 * 所以必须把 value 映射回 label。
 */
function displayValue(v) {
  if (v == null || v === EMPTY) return ''
  const hit = props.options.find((o) => toInner(o.value) === v)
  return hit ? String(hit.label) : ''
}
</script>

<template>
  <!-- 可筛选：Combobox（自带过滤，输入即筛） -->
  <ComboboxRoot
    v-if="filterable"
    :model-value="innerValue"
    :disabled="disabled || loading"
    :reset-search-term-on-blur="true"
    :reset-search-term-on-select="true"
    :open-on-focus="true"
    :ignore-filter="false"
    @update:model-value="onChange"
  >
    <ComboboxAnchor class="yz-select__anchor">
      <ComboboxInput
        v-model="search"
        class="yz-select__search"
        :display-value="displayValue"
        :placeholder="placeholder"
        :aria-label="ariaLabel"
        :disabled="disabled || loading"
        autocomplete="off"
      />
      <button
        v-if="clearable && hasValue"
        type="button"
        class="yz-select__clear"
        :aria-label="`清除${ariaLabel || '选择'}`"
        @click.stop="onChange(null)"
        @pointerdown.stop
        @keydown.stop
      >
        <LucideX :size="13" aria-hidden="true" />
      </button>
      <ChevronDown class="yz-select__chevron" :size="14" aria-hidden="true" />
    </ComboboxAnchor>
    <ComboboxPortal>
      <ComboboxContent class="yz-pop" position="popper" :side-offset="4" align="start">
        <ComboboxViewport class="yz-pop__viewport">
          <ComboboxItem
            v-for="opt in options"
            :key="String(opt.value)"
            :value="toInner(opt.value)"
            :text-value="opt.label"
            :disabled="opt.disabled || false"
            class="yz-option"
          >
            <ComboboxItemIndicator class="yz-option__check">
              <Check :size="13" aria-hidden="true" />
            </ComboboxItemIndicator>
            <span class="yz-option__label">{{ opt.label }}</span>
          </ComboboxItem>
          <ComboboxEmpty class="yz-pop__empty">没有匹配的选项</ComboboxEmpty>
        </ComboboxViewport>
      </ComboboxContent>
    </ComboboxPortal>
  </ComboboxRoot>

  <!-- 不可筛选：Select -->
  <SelectRoot
    v-else
    :model-value="innerValue"
    :disabled="disabled || loading"
    @update:model-value="onChange"
  >
    <!-- 清除按钮必须是 SelectTrigger 的**兄弟**，不能嵌在里面：
         触发器本身是 <button>，<button> 里再放 <button> 是非法 HTML；
         而且点它会连带触发触发器、打开下拉，打开的下拉又会给页面其他元素
         加 pointer-events:none（Reka 的 DismissableLayer），后续控件全部点不动。 -->
    <div :class="cn('yz-select', clearable && hasValue && 'yz-select--has-clear')">
      <SelectTrigger :class="triggerClass" :aria-label="ariaLabel">
        <!-- 自己渲染选中项的文字，不用 Reka 的 SelectValue 输出：它从 optionsSet
             读 label，而 optionsSet 由 SelectItem 挂载时注册 —— 内容在 Portal 里
             默认不挂载，所以首次渲染是空的（实测）。SelectValue 仍要挂上：
             Reka 靠它定位 valueElement（气泡 <select> 的同步与关闭后还焦点）。 -->
        <SelectValue :placeholder="placeholder" class="hidden" aria-hidden="true" />
        <span class="yz-select__label" :data-placeholder="selectedLabel ? undefined : ''">
          {{ selectedLabel || placeholder }}
        </span>
        <SelectIcon class="yz-select__icon">
          <ChevronDown :size="14" aria-hidden="true" />
        </SelectIcon>
      </SelectTrigger>
      <button
        v-if="clearable && hasValue"
        type="button"
        class="yz-select__clear"
        :aria-label="`清除${ariaLabel || '选择'}`"
        @click="onChange(null)"
      >
        <LucideX :size="13" aria-hidden="true" />
      </button>
    </div>
    <SelectPortal>
      <SelectContent class="yz-pop" position="popper" :side-offset="4" align="start">
        <SelectViewport class="yz-pop__viewport">
          <SelectItem
            v-for="opt in options"
            :key="String(opt.value)"
            :value="toInner(opt.value)"
            :text-value="opt.label"
            :disabled="opt.disabled || false"
            class="yz-option"
          >
            <SelectItemText class="yz-option__label">{{ opt.label }}</SelectItemText>
            <SelectItemIndicator class="yz-option__check">
              <Check :size="13" aria-hidden="true" />
            </SelectItemIndicator>
          </SelectItem>
        </SelectViewport>
      </SelectContent>
    </SelectPortal>
  </SelectRoot>
</template>
