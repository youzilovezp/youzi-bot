<script setup>
/**
 * 轻提示（Reka Tooltip）。
 *
 * 只用于「解释一个图标 / 缩写」。vxe-table 的 show-overflow 自己有 tooltip，
 * 不要在这里重复做表格的溢出提示。
 */
import { TooltipContent, TooltipPortal, TooltipRoot, TooltipTrigger } from 'reka-ui'

defineProps({
  content: { type: String, default: '' },
  side: { type: String, default: 'top' },
  /** 毫秒：键盘聚焦时立即出，鼠标悬停要等一下（避免划过时满屏提示） */
  delay: { type: Number, default: 240 },
})
</script>

<template>
  <TooltipRoot :delay-duration="delay">
    <TooltipTrigger as-child>
      <slot name="trigger" />
    </TooltipTrigger>
    <TooltipPortal>
      <TooltipContent class="yz-tooltip" :side="side" :side-offset="6">
        {{ content }}
      </TooltipContent>
    </TooltipPortal>
  </TooltipRoot>
</template>
