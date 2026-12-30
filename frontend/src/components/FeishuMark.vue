<script setup>
/**
 * 飞书品牌标识。
 *
 * 图形取自飞书开放平台自己的 favicon
 * （lf-package-cn.feishucdn.com/obj/feishu-static/lark/open/website/favicon-logo.svg），
 * 去掉白底方块、只留三色飞鸟：白底在暗色面板上是一块漂浮的亮砖。
 * 官方没有单色版，也没有更干净的矢量源，simple-icons 与 iconify 都没有飞书条目
 * —— 要改形状先回原地址取，别手绘。
 */
defineProps({
  /** 高度（px）。宽度按 viewBox 比例 13.9 : 11.2 算，不写死，免得被拉变形。 */
  size: { type: Number, default: 14 },
})
</script>

<template>
  <img
    src="/feishu-mark.svg"
    alt=""
    :height="size"
    :width="Number((size * 13.9 / 11.2).toFixed(1))"
    class="feishu-mark"
  />
</template>

<style scoped>
.feishu-mark {
  display: block;
  flex: none;
}
</style>
