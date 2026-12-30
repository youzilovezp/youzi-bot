<template>
  <!-- 打回（复验不通过）：卡片动作区与详情弹窗共用这一份。
       为什么需要弹窗而不是点了就打回：
         1. 打回会把重开次数 +1（事件派生，退不回去，只能再走一次撤销）；
         2. 产品要回答的第一个问题是「这一轮为什么被打回」，原因不写进事件就永远查不到。
       原因必填，服务端同样会拦（verify_follow_up 里 CommandError → 400）。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    title="打回这张工单"
    width="min(520px, 94vw)"
    initial-focus="#reject-fu-reason"
    @update:show="onUpdateShow"
  >
    <div v-if="target" class="rej-target">
      <span v-if="target.code" class="rej-target-code tabular-nums">{{ target.code }}</span>
      <span class="rej-target-title">{{ target.title }}</span>
    </div>

    <div v-if="target" class="rej-flow">
      <span class="rej-flow-label">把状态从</span>
      <span class="yz-pill" :class="`yz-pill--${target.status}`">{{ target.status }}</span>
      <span class="rej-flow-label">退回</span>
      <span class="yz-pill yz-pill--处理中">处理中</span>
      <span class="rej-flow-label">，重开次数 +1</span>
    </div>

    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="reject-fu-reason">打回原因</label>
      <YzInput
        id="reject-fu-reason"
        v-model="reason"
        type="textarea"
        placeholder="例如：导出报表还是会缺最后一列"
        :autosize="{ minRows: 2, maxRows: 5 }"
        aria-required="true"
        :status="error ? 'error' : undefined"
      />
      <p class="yz-field-hint">写进这条工单的处理记录，之后在详情里能看到。</p>
      <p v-if="error" class="yz-field__error" role="alert">{{ error }}</p>
    </div>

    <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

    <template #footer>
      <div class="yz-field-actions">
        <YzButton :disabled="submitting" @click="onUpdateShow(false)">取消</YzButton>
        <YzButton
          variant="danger"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          确认打回
        </YzButton>
      </div>
    </template>
  </YzModal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { runTransition } from '../followUpState.js'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 要打回的工单对象（来自看板列表 / 详情弹窗） */
  target: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'rejected'])

const reason = ref('')
const error = ref('')
const submitting = ref(false)
const liveMessage = ref('')

/** 填过理由就禁用 Esc 关闭，避免丢掉已填内容（与撤销弹窗同一规则） */
const hasContent = computed(() => Boolean(reason.value.trim()))

function onUpdateShow(v) {
  emit('update:show', v)
}

watch(
  () => [props.show, props.target],
  () => {
    if (!props.show) return
    reason.value = ''
    error.value = ''
    liveMessage.value = ''
  },
  { immediate: true }
)

async function submit() {
  if (submitting.value) return
  error.value = ''
  if (!reason.value.trim()) {
    error.value = '请填写打回原因'
    liveMessage.value = '打回原因必填'
    return
  }
  submitting.value = true
  try {
    await runTransition(props.target.status, '处理中', api, props.target.id, {
      reason: reason.value.trim(),
    })
    notify.success('已打回，工单退回「处理中」')
    emit('update:show', false)
    emit('rejected')
  } catch (e) {
    error.value = errorText(e)
    liveMessage.value = error.value
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.rej-target {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  line-height: 1.5;
}
.rej-target-code {
  flex: none;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  font-family: var(--yz-font-mono);
}
.rej-target-title { font-weight: 500; word-break: break-word; }
.rej-flow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  margin: 0.625rem 0 0.25rem;
}
.rej-flow-label {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}
</style>
