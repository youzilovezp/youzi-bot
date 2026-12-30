<script setup>
/**
 * 确认框宿主：读 feedback.js 的 confirmState 并渲染 YzConfirm。
 *
 * 为什么需要它：confirm() 是给「非组件代码」（api 层、事件回调）用的，
 * 所以状态放在模块级 ref 里，由这个常驻在 App 根部的组件渲染。
 */
import { confirmState, resolveConfirm } from '../../feedback.js'
import YzConfirm from './YzConfirm.vue'
</script>

<template>
  <YzConfirm
    :show="Boolean(confirmState)"
    :title="confirmState?.title"
    :content="confirmState?.content"
    :positive-text="confirmState?.positiveText"
    :negative-text="confirmState?.negativeText"
    :type="confirmState?.type"
    @confirm="resolveConfirm(true)"
    @cancel="resolveConfirm(false)"
  />
</template>
