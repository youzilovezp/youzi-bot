<script setup>
/**
 * 输入框（单行 / 多行 / 密码）。
 *
 * 三个可访问性要点：
 *   - 外层是一个普通 div，`aria-label` 挂在**真正的 input/textarea 上**（naive-ui
 *     把它挂在外层，读屏聚焦时无名，要靠 MutationObserver 补 —— 这里直接做对）；
 *   - `id` 透传给内部元素，`<label for>` 能命中；
 *   - 错误态用 `aria-invalid` + `aria-describedby` 指向错误文案。
 */
import { computed, ref, useAttrs } from 'vue'
import { Eye, EyeOff, LucideX } from '@lucide/vue'
import { cn } from './cn.js'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  modelValue: { type: [String, Number], default: '' },
  /** text / textarea / password */
  type: { type: String, default: 'text' },
  placeholder: { type: String, default: '' },
  id: { type: String, default: undefined },
  name: { type: String, default: undefined },
  disabled: { type: Boolean, default: false },
  readonly: { type: Boolean, default: false },
  /** 'error' 时描边转红并写 aria-invalid */
  status: { type: String, default: undefined },
  /** 错误文案：存在时渲染在下面并被 aria-describedby 引用 */
  error: { type: String, default: '' },
  /** textarea 的行数范围 */
  autosize: { type: Object, default: null },
  maxlength: { type: [Number, String], default: undefined },
  /** 有内容时显示清除按钮 */
  clearable: { type: Boolean, default: false },
  /** 密码框：点眼睛切明文（默认不切） */
  showPasswordOn: { type: String, default: undefined },
  /** 无 label[for] 时给的可访问名 */
  ariaLabel: { type: String, default: undefined },
  /** sm / lg */
  size: { type: String, default: 'sm' },
})

const emit = defineEmits(['update:modelValue', 'keydown', 'blur', 'focus'])
const attrs = useAttrs()
const rootRef = ref(null)

const revealed = ref(false)
const isPassword = computed(() => props.type === 'password')
const resolvedType = computed(() =>
  isPassword.value ? (revealed.value ? 'text' : 'password') : props.type
)

const uid = `yz-input-${Math.random().toString(36).slice(2, 9)}`
const errorId = computed(() => (props.error ? `${props.id || uid}-error` : undefined))

const innerAttrs = computed(() => {
  const { class: _c, style: _s, ...rest } = attrs
  return rest
})

const rows = computed(() => {
  if (!props.autosize) return undefined
  return { min: props.autosize.minRows ?? 2, max: props.autosize.maxRows ?? 6 }
})

function onInput(e) {
  emit('update:modelValue', e.target.value)
  if (rows.value) {
    const el = e.target
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, rows.value.max * 1.5 * 16)}px`
  }
}

function clear() {
  emit('update:modelValue', '')
  rootRef.value?.querySelector('input, textarea')?.focus()
}
</script>

<template>
  <div ref="rootRef" :class="cn('yz-field', size === 'lg' && 'yz-field--lg')">
    <div :class="cn('yz-input', status === 'error' && 'yz-input--error', disabled && 'yz-input--disabled')">
      <textarea
        v-if="type === 'textarea'"
        :id="id"
        :name="name"
        :value="modelValue"
        :placeholder="placeholder"
        :disabled="disabled"
        :readonly="readonly"
        :maxlength="maxlength"
        :rows="rows?.min ?? 3"
        :aria-label="ariaLabel"
        :aria-invalid="status === 'error' ? 'true' : undefined"
        :aria-describedby="errorId"
        class="yz-input__el yz-input__el--area"
        v-bind="innerAttrs"
        @input="onInput"
        @keydown="emit('keydown', $event)"
        @blur="emit('blur', $event)"
        @focus="emit('focus', $event)"
      ></textarea>
      <input
        v-else
        :id="id"
        :name="name"
        :type="resolvedType"
        :value="modelValue"
        :placeholder="placeholder"
        :disabled="disabled"
        :readonly="readonly"
        :maxlength="maxlength"
        :aria-label="ariaLabel"
        :aria-invalid="status === 'error' ? 'true' : undefined"
        :aria-describedby="errorId"
        class="yz-input__el"
        v-bind="innerAttrs"
        @input="onInput"
        @keydown="emit('keydown', $event)"
        @blur="emit('blur', $event)"
        @focus="emit('focus', $event)"
      />
      <button
        v-if="clearable && String(modelValue ?? '') !== '' && !disabled"
        type="button"
        class="yz-input__clear"
        aria-label="清除"
        @click="clear"
      >
        <LucideX :size="13" aria-hidden="true" />
      </button>
      <button
        v-if="isPassword && showPasswordOn"
        type="button"
        class="yz-input__toggle"
        :aria-label="revealed ? '隐藏密码' : '显示密码'"
        :aria-pressed="revealed ? 'true' : 'false'"
        @click="revealed = !revealed"
      >
        <EyeOff v-if="revealed" :size="14" aria-hidden="true" />
        <Eye v-else :size="14" aria-hidden="true" />
      </button>
    </div>
    <p v-if="error" :id="errorId" class="yz-field__error">{{ error }}</p>
  </div>
</template>
