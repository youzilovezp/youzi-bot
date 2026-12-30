<script setup>
/**
 * 按钮。
 *
 * 变体：primary（主操作，全屏一屏最多一处）/ secondary（默认）/ ghost（表格行内、工具条）
 *      / tint（品牌描边，弱于 primary 但仍认得出品牌）/ danger（破坏性操作）
 * 尺寸：sm（28px，主力）/ lg（36px，登录与空状态的主行动）
 *
 * 命中区与视觉尺寸分离（WCAG 2.5.5）：视觉保持 28px，命中区用伪元素撑到 44×44。
 * 伪元素不参与布局，视觉上看不出来。
 */
import { computed, useAttrs } from 'vue'
import { Loader2 } from '@lucide/vue'
import { cn } from './cn.js'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  /** primary / secondary / ghost / tint / danger */
  variant: { type: String, default: 'secondary' },
  /** sm / lg */
  size: { type: String, default: 'sm' },
  /** 加载中：禁用并显示转圈，不改宽度 */
  loading: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  /** 渲染成什么标签（默认 button；导航用 router-link 时传 as） */
  as: { type: [String, Object], default: 'button' },
})

const attrs = useAttrs()

const isNativeButton = computed(() => props.as === 'button')

const classes = computed(() =>
  cn(
    'yz-btn',
    `yz-btn--${props.variant}`,
    `yz-btn--${props.size}`,
    props.loading && 'yz-btn--loading',
    attrs.class,
  )
)
</script>

<template>
  <component
    :is="as"
    v-bind="attrs"
    :class="classes"
    :disabled="isNativeButton ? disabled || loading : undefined"
    :aria-disabled="!isNativeButton && (disabled || loading) ? 'true' : undefined"
    :aria-busy="loading ? 'true' : undefined"
    :type="isNativeButton ? attrs.type || 'button' : undefined"
    :data-variant="variant"
  >
    <Loader2 v-if="loading" class="yz-btn__spin" :size="14" aria-hidden="true" />
    <slot />
  </component>
</template>
