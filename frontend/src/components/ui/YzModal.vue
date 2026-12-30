<script setup>
/**
 * 弹窗（Reka Dialog）。
 *
 * 离场动画必须是 **CSS keyframes**（不是 transition）：Reka 的 Presence 靠
 * `getComputedStyle(node).animationName` + `animationend` 判定何时卸载，
 * 只写 transition 的话它在关闭的瞬间就卸载，退场动画播不出来。
 *
 * `maskClosable=false` 时点遮罩不关（表单填了一半不能被误触丢掉）。
 */
import { computed, nextTick } from 'vue'
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'
import { LucideX } from '@lucide/vue'
import { cn } from './cn.js'

// DialogRoot 不渲染 DOM，attrs 不能落在它身上（会丢失 class）
defineOptions({ inheritAttrs: false })

const props = defineProps({
  show: { type: Boolean, default: false },
  title: { type: String, default: '' },
  /** 副标题 / 说明（读屏靠它知道这个弹窗在说什么） */
  description: { type: String, default: '' },
  /** 点遮罩是否关闭 */
  maskClosable: { type: Boolean, default: true },
  /** Esc 是否关闭 */
  closeOnEsc: { type: Boolean, default: true },
  /** 是否显示右上角关闭按钮 */
  closable: { type: Boolean, default: true },
  /** CSS 宽度，缺省 560px 且不超 94vw */
  width: { type: String, default: '' },
  /** 底部操作区是否有内容（有就不画默认的关闭按钮） */
  hideFooter: { type: Boolean, default: false },
  /**
   * 打开时聚焦哪个元素（CSS 选择器）。
   *
   * 不给就落在**第一个可 tab 元素**上 —— Reka 的 FocusScope 挂载时是
   * `focusFirst(getTabbableCandidates(container))`，它**不认 `[autofocus]` 属性**，
   * 而 YzModal 的头部有关闭按钮，所以默认焦点会落在关闭按钮上。
   * 表单弹窗要聚焦首个输入框就得显式给：`initial-focus="#req-title"`。
   */
  initialFocus: { type: String, default: '' },
})

const emit = defineEmits(['update:show'])

const contentStyle = computed(() => ({
  width: props.width || 'min(560px, 94vw)',
}))

/** Esc 关闭：closeOnEsc=false 时拦下，弹窗保持打开 */
function onEscapeKeyDown(e) {
  if (!props.closeOnEsc) e.preventDefault()
}

/** 点遮罩关闭：maskClosable=false 时拦下（表单填了一半不能被误触丢掉） */
function onPointerDownOutside(e) {
  if (!props.maskClosable) e.preventDefault()
}

/**
 * Reka 的 DismissableLayer 对「点外面」会依次派发 pointerDownOutside 与
 * interactOutside；只要有一个被 preventDefault，关闭就被取消。
 * 这里两个都拦，免得只拦一个时点遮罩仍能关。
 */
function onInteractOutside(e) {
  if (!props.maskClosable) e.preventDefault()
}

/**
 * 打开时把焦点放到 initialFocus 指向的元素上。
 *
 * 必须 preventDefault：FocusScope 派发 AUTOFOCUS_ON_MOUNT 事件后，
 * `if (!mountEvent.defaultPrevented)` 才会跳过它自己的
 * `focusFirst(getTabbableCandidates(container))`。不拦的话它照样把焦点
 * 放到第一个可 tab 元素（关闭按钮）上，跟我们抢。
 *
 * 元素此时还没渲染完（弹窗内容刚挂载、v-if 分支可能还没定），
 * 所以等一个 nextTick 再找；找不到就交回默认行为。
 */
async function onOpenAutoFocus(e) {
  if (!props.initialFocus) return
  e.preventDefault()
  await nextTick()
  const el = document.querySelector(props.initialFocus)
  if (el && typeof el.focus === 'function') {
    el.focus()
    if (el.select && el.tagName === 'INPUT') el.select()
  }
}
</script>

<template>
  <DialogRoot :open="show" @update:open="emit('update:show', $event)">
    <DialogPortal>
      <DialogOverlay class="yz-overlay" />
      <DialogContent
        :class="cn('yz-modal', $attrs.class)"
        :style="contentStyle"
        @pointer-down-outside="onPointerDownOutside"
        @escape-key-down="onEscapeKeyDown"
        @interact-outside="onInteractOutside"
        @open-auto-focus="onOpenAutoFocus"
      >
        <header v-if="title || closable || $slots.header" class="yz-modal__head">
          <slot name="header">
            <DialogTitle class="yz-modal__title">{{ title }}</DialogTitle>
          </slot>
          <DialogClose v-if="closable" class="yz-modal__close" aria-label="关闭">
            <LucideX :size="16" aria-hidden="true" />
          </DialogClose>
        </header>

        <!-- 读屏需要一个 description 才不会把整个内容念一遍；
             没有真说明时给一个视觉隐藏的。 -->
        <DialogDescription :class="description ? 'yz-modal__desc' : 'sr-only'">
          {{ description || title || '弹窗内容' }}
        </DialogDescription>

        <div class="yz-modal__body">
          <slot />
        </div>

        <footer v-if="!hideFooter && $slots.footer" class="yz-modal__foot">
          <slot name="footer" />
        </footer>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
