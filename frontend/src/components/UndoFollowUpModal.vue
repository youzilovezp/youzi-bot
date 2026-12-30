<template>
  <!-- 撤销上一次状态变更（看板移动可逆）。撤销原因必填，撤销会留审计与时间线事件。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    title="撤销上一次移动"
    width="min(520px, 94vw)"
    initial-focus="#undo-reason"
    @update:show="onUpdateShow"
  >
    <div v-if="target" class="undo-target">
      <span v-if="target.code" class="undo-target-code tabular-nums">{{ target.code }}</span>
      <span class="undo-target-title">{{ target.title }}</span>
    </div>

    <div v-if="target" class="undo-flow">
      <span class="undo-flow-label">把状态从</span>
      <span class="yz-pill" :class="`yz-pill--${target.status}`">{{ target.status }}</span>
      <span class="undo-flow-label">退回</span>
      <span class="yz-pill yz-pill--plain">{{ target.undo_target_status }}</span>
    </div>

    <p v-if="target?.undo_actor_name" class="yz-note undo-actor">
      上一次移动：{{ target.undo_actor_name }}
    </p>

    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="undo-reason">撤销原因</label>
      <YzInput
        id="undo-reason"
        v-model="reason"
        type="textarea"
        placeholder="例如：拖错了列"
        :autosize="{ minRows: 2, maxRows: 5 }"
        aria-required="true"
        :status="error ? 'error' : undefined"
      />
      <p v-if="error" class="yz-field__error" role="alert">{{ error }}</p>
    </div>

    <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

    <template #footer>
      <div class="yz-field-actions">
        <YzButton :disabled="submitting" @click="onUpdateShow(false)">取消</YzButton>
        <YzButton
          variant="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          确认撤销
        </YzButton>
      </div>
    </template>
  </YzModal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  target: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'undone'])

const reason = ref('')
const error = ref('')
const submitting = ref(false)
const liveMessage = ref('')

/** 填过理由就禁用 Esc 关闭，避免丢掉已填内容 */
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
    error.value = '请填写撤销原因'
    liveMessage.value = '撤销原因必填'
    return
  }
  submitting.value = true
  try {
    const res = await api.undoFollowUp(props.target.id, {
      reason: reason.value.trim(),
    })
    notify.success(`已撤销，状态退回「${res.status}」`)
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
.undo-target {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  line-height: 1.5;
}
.undo-target-code {
  flex: none;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  font-family: var(--yz-font-mono);
}
.undo-target-title { font-weight: 500; word-break: break-word; }
.undo-flow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  margin: 0.625rem 0 0.25rem;
}
.undo-flow-label {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}
.undo-actor { margin: 0.25rem 0 0; }
</style>
