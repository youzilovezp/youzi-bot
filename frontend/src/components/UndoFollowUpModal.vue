<template>
  <!-- 撤销上一次状态变更（看板移动要可逆）。

       为什么必须填理由：撤销会把工单退回上一个状态，工单状态是业绩口径
       （修复时长、返工周期等指标）的输入。没有理由的改写等于悄悄改数据。
       撤销会留审计（谁、何时、从哪到哪、为什么），并在工单时间线上留一条
       「撤销」事件。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    preset="card"
    :bordered="false"
    title="撤销上一次移动"
    class="pm-modal"
    :style="{ width: 'min(520px, 94vw)' }"
    @update:show="onUpdateShow"
  >
      <div class="note">
        把工单退回上一次移动前的状态。谁撤的、什么时候撤的、为什么撤，都会记下来。
      </div>

      <div v-if="target" class="note note--tight">
        <strong>{{ target.title }}</strong>
      </div>

      <div v-if="target" class="undo-flow">
        <n-tag size="small" type="default">{{ target.undo_target_status }}</n-tag>
        <span class="arrow">← 撤销 ←</span>
        <n-tag size="small" type="warning">{{ target.status }}</n-tag>
      </div>

      <div v-if="target?.undo_actor_name" class="note note--tight">
        上一次移动由 <strong>{{ target.undo_actor_name }}</strong> 执行
      </div>

      <div class="field-row">
        <label class="field-label field-label--required" for="undo-reason">为什么撤销</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'undo-reason' }"
          v-model:value="reason"
          placeholder="写清为什么撤，如：拖错了列"
          :autosize="{ minRows: 2, maxRows: 5 }"
        />
        <p class="field-hint">这条会记下来，事后查得到谁撤的、为什么撤</p>
      </div>

      <div v-if="error" class="field-error" role="alert">{{ error }}</div>
      <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>
    <template #footer>
      <div class="field-actions">
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
        <n-button
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          确认撤销
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  target: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'undone'])

const reason = ref('')
const error = ref('')
const submitting = ref(false)
const liveMessage = ref('')

/**
 * 有没有填过内容。填了就禁 Esc 关闭：撤销理由是必填的审计依据，
 * 按 Esc 静默丢掉它等于悄悄改数据（实测过：填好理由按 Esc，
 * 弹窗关闭、内容丢弃、无任何提示）。
 * 空的时候 Esc 照常能关，那正是用户想干的事。
 */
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
    error.value = '必须写清楚为什么撤销'
    liveMessage.value = '撤销原因必填'
    return
  }
  submitting.value = true
  try {
    const res = await api.undoFollowUp(props.target.id, {
      reason: reason.value.trim(),
    })
    notify.success(`已撤销，工单退回「${res.status}」`)
    emit('update:show', false)
    emit('undone')
  } catch (e) {
    error.value = errorText(e)
    liveMessage.value = error.value
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.undo-flow {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  margin: var(--pm-gap-8) 0 2px;
}
.arrow {
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-sm);
}
.note--tight { margin: var(--pm-gap-6) 0 0; }
</style>

