<template>
  <!-- 管理员修改打回时间：改 rejections.rejected_at，修改原因必填。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    title="修改打回时间"
    width="min(520px, 94vw)"
    initial-focus="#rejection-reason"
    @update:show="onUpdateShow"
  >
    <div v-if="target" class="corr-target">
      <span class="corr-target-title">第 {{ target.round_no }} 轮打回</span>
      <span v-if="target.project_name" class="corr-target-sub">{{ target.project_name }}</span>
    </div>
    <p v-if="target?.summary" class="yz-note corr-summary">{{ target.summary }}</p>

    <div class="yz-field-row">
      <span class="yz-field-label yz-field-label--required">打回时间</span>
      <div class="corr-datetime">
        <YzDatePicker
          v-model="newTime"
          mode="datetime"
          format="yyyy-MM-dd HH:mm"
          aria-label="打回时间"
          placeholder="选择日期和时间"
          clearable
        />
      </div>
      <p class="yz-field-hint">当前：{{ originalText }}</p>
    </div>

    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="rejection-reason">修改原因</label>
      <YzInput
        id="rejection-reason"
        v-model="reason"
        type="textarea"
        placeholder="说明哪里不对、应改成什么"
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
          保存修改
        </YzButton>
      </div>
    </template>
  </YzModal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'
import YzDatePicker from './ui/YzDatePicker.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  target: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'corrected'])

const newTime = ref(null)
const prefilledTime = ref(null)
const reason = ref('')
const error = ref('')
const submitting = ref(false)
const liveMessage = ref('')

const originalText = computed(() =>
  props.target?.rejected_at ? formatDateTime(props.target.rejected_at) : '未记录'
)

/** 填过内容就禁用 Esc 关闭；时间与预填值比较，未改动不算填过 */
const hasContent = computed(
  () =>
    Boolean(reason.value.trim()) ||
    (newTime.value != null && newTime.value !== prefilledTime.value)
)

function onUpdateShow(v) {
  emit('update:show', v)
}

function toTs(iso) {
  if (!iso) return null
  const t = new Date(iso).getTime()
  return Number.isNaN(t) ? null : t
}

watch(
  () => [props.show, props.target],
  () => {
    if (!props.show || !props.target) return
    reason.value = ''
    error.value = ''
    liveMessage.value = ''
    const ts = toTs(props.target.rejected_at)
    newTime.value = ts
    prefilledTime.value = ts
  },
  { immediate: true }
)

async function submit() {
  if (submitting.value) return
  error.value = ''
  if (!reason.value.trim()) {
    error.value = '请填写修改原因'
    liveMessage.value = '修改原因必填'
    return
  }
  if (newTime.value == null) {
    error.value = '请选择打回时间'
    liveMessage.value = error.value
    return
  }
  submitting.value = true
  try {
    await api.correctRejectionTime(props.target.id, {
      rejected_at: new Date(newTime.value).toISOString(),
      reason: reason.value.trim(),
    })
    notify.success('已修改')
    emit('update:show', false)
    emit('corrected', { follow_up_id: props.target?.id })
  } catch (e) {
    error.value = errorText(e)
    liveMessage.value = error.value
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.corr-target {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  line-height: 1.5;
}
.corr-target-title { font-weight: 500; }
.corr-target-sub {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}
.corr-summary {
  margin: 0.25rem 0 0.5rem;
}
/* 宽度挂在包裹层：YzDatePicker 的根是 PopoverRoot（不渲染 DOM），class 落不到触发器上 */
.corr-datetime { width: 14rem; max-width: 100%; }
</style>
