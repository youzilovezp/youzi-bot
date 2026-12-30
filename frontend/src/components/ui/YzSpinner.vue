<script setup>
/**
 * 加载遮罩。
 *
 * 延迟 200ms 才真的上遮罩（SPIN_DELAY_MS）：本地接口实测 89ms 就回来了，
 * 一 loading 就上遮罩会让用户看到一张点不动的灰表，而数据早就到了。
 * 短暂加载完全不闪；真的慢（接口 2 秒）时遮罩照常出现。
 *
 * 遮罩期间内容 `pointer-events: none` —— 避免用户在数据没到时点出重复请求。
 */
import { computed, onUnmounted, ref, watch } from 'vue'
import { Loader2 } from '@lucide/vue'
import { SPIN_DELAY_MS } from '../../utils/spin.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 延迟（毫秒）；传 0 立即出 */
  delay: { type: Number, default: SPIN_DELAY_MS },
  label: { type: String, default: '正在加载' },
})

const visible = ref(false)
let timer = 0

watch(
  () => props.show,
  (on) => {
    clearTimeout(timer)
    if (!on) {
      visible.value = false
      return
    }
    if (props.delay <= 0) {
      visible.value = true
      return
    }
    timer = setTimeout(() => {
      visible.value = true
    }, props.delay)
  },
  { immediate: true }
)

onUnmounted(() => clearTimeout(timer))

const classes = computed(() => ['yz-spin', visible.value && 'yz-spin--on'])
</script>

<template>
  <div :class="classes">
    <slot />
    <div class="yz-spin__mask" aria-hidden="true"></div>
    <div class="yz-spin__body" role="status">
      <Loader2 class="yz-spin__icon" :size="18" aria-hidden="true" />
      <span class="sr-only">{{ label }}</span>
    </div>
  </div>
</template>
