<script setup>
/**
 * 筛选栏：把「一组带标签的筛选控件」包成统一的一行。
 *
 * 为什么要有这个原语（2026-12-31）：
 * 看板、项目列表、缺陷、验收、个人记录、空间各写各的筛选区 ——
 * 标签在上还是在下、间距多大、窄屏怎么换行，各页都不一样。
 * 同一类东西长得不一样，页面之间就没有「一个系统」的感觉。
 *
 * 两种形态（都是合理的，别强行统一）：
 * - 竖排（默认）：标签在上、控件在下。控件少、要让人看清「筛的是什么」。
 * - compact：标签在左、控件在右，同一行。省垂直空间，控件多时用。
 *
 * 尾部用 yz-filter-bar__spacer 把「清空筛选」之类的动作推到右边。
 */
defineProps({
  /** compact：标签在左、控件在右，同一行 */
  compact: { type: Boolean, default: false },
  /** 窄屏（<900px）下每个筛选项占满一行 */
  stack: { type: Boolean, default: true },
})
</script>

<template>
  <div
    class="yz-filter-bar"
    :class="{ 'yz-filter-bar--compact': compact, 'yz-filter-bar--stack': stack && !compact }"
  >
    <slot />
  </div>
</template>