<template>
  <!-- 打回（复验不通过）：卡片动作区与详情弹窗共用这一份。
       为什么需要弹窗而不是点了就打回：
         1. 打回会把重开次数 +1（事件派生，退不回去，只能再走一次撤销）；
         2. 产品要回答的第一个问题是「这一轮为什么被打回」，原因不写进事件就永远查不到。
       原因必填，服务端同样会拦（verify_follow_up 里 CommandError → 400）。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    preset="card"
    :bordered="false"
    title="打回这张工单"
    class="pm-modal"
    :style="{ width: 'min(520px, 94vw)' }"
    @update:show="onUpdateShow"
  >
    <div v-if="target" class="rej-target">
      <span v-if="target.code" class="rej-target-code">{{ target.code }}</span>
      <span class="rej-target-title">{{ target.title }}</span>
    </div>

    <div v-if="target" class="rej-flow">
      <span class="rej-flow-label">把状态从</span>
      <n-tag size="small" type="warning">{{ target.status }}</n-tag>
      <span class="rej-flow-label">退回</span>
      <n-tag size="small" type="default">处理中</n-tag>
      <span class="rej-flow-label">，重开次数 +1</span>
    </div>

    <div class="field-row">
      <label class="field-label field-label--required" for="reject-fu-reason">打回原因</label>
      <n-input
        type="textarea"
        :input-props="{ id: 'reject-fu-reason' }"
        v-model:value="reason"
        placeholder="例如：导出报表还是会缺最后一列"
        :autosize="{ minRows: 2, maxRows: 5 }"
      />
      <p class="field-hint">写进这条工单的处理记录，之后在详情里能看到。</p>
    </div>

    <div v-if="error" class="field-error" role="alert">{{ error }}</div>
    <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>
    <template #footer>
      <div class="field-actions">
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
        <n-button
          type="error"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          确认打回
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { runTransition } from '../followUpState.js'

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
  gap: var(--pm-gap-8);
  color: var(--pm-ink);
  font-size: var(--pm-text-body);
  line-height: 1.5;
}
.rej-target-code {
  flex: none;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  font-variant-numeric: tabular-nums;
}
.rej-target-title { font-weight: 500; word-break: break-word; }
.rej-flow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-6);
  margin: var(--pm-gap-10) 0 var(--pm-gap-4);
}
.rej-flow-label {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
</style>
