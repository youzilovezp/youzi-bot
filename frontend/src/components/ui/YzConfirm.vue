<script setup>
/**
 * 确认框（Reka AlertDialog）。
 *
 * 与 YzModal 分开是因为语义不同：AlertDialog 打开时**不会**因为点外面而关闭，
 * 焦点被锁在里面，Esc 等同于「取消」。破坏性操作的二次确认用它。
 *
 * 由 feedback.js 的 confirm() 程序化驱动（Promise<boolean>），
 * 所以这里把三个动作都暴露成事件。
 */
import {
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
} from 'reka-ui'
import YzButton from './YzButton.vue'

defineProps({
  show: { type: Boolean, default: false },
  title: { type: String, default: '请确认' },
  content: { type: String, default: '' },
  positiveText: { type: String, default: '确定' },
  negativeText: { type: String, default: '取消' },
  /** warning / danger —— 只影响确认按钮的配色 */
  type: { type: String, default: 'warning' },
  loading: { type: Boolean, default: false },
})

defineEmits(['confirm', 'cancel'])
</script>

<template>
  <AlertDialogRoot :open="show">
    <AlertDialogPortal>
      <AlertDialogOverlay class="yz-overlay" />
      <AlertDialogContent class="yz-modal yz-confirm">
        <AlertDialogTitle class="yz-modal__title">{{ title }}</AlertDialogTitle>
        <AlertDialogDescription class="yz-modal__desc">{{ content }}</AlertDialogDescription>
        <div class="yz-confirm__actions">
          <AlertDialogCancel as-child>
            <YzButton variant="secondary" @click="$emit('cancel')">{{ negativeText }}</YzButton>
          </AlertDialogCancel>
          <AlertDialogAction as-child>
            <YzButton
              :variant="type === 'danger' ? 'danger' : 'primary'"
              :loading="loading"
              @click="$emit('confirm')"
            >
              {{ positiveText }}
            </YzButton>
          </AlertDialogAction>
        </div>
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>
