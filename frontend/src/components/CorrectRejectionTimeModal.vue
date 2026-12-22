<template>
  <!-- 管理员修改打回时间：改 rejections.rejected_at，修改原因必填。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    preset="card"
    :bordered="false"
    title="修改打回时间"
    class="pm-modal"
    :style="{ width: 'min(520px, 94vw)' }"
    @update:show="onUpdateShow"
  >
      <div v-if="target" class="corr-target">
        <span class="corr-target-title">第 {{ target.round_no }} 轮打回</span>
        <span v-if="target.project_name" class="corr-target-sub">{{ target.project_name }}</span>
      </div>
      <p v-if="target?.summary" class="note corr-summary">{{ target.summary }}</p>

      <div class="field-row">
        <span class="field-label field-label--required">打回时间</span>
        <n-date-picker
          v-model:value="newTime"
          type="datetime"
          format="yyyy-MM-dd HH:mm"
          class="corr-datetime"
          aria-label="打回时间"
          placeholder="选择日期和时间"
          clearable
        />
        <p class="field-hint">当前：{{ originalText }}</p>
      </div>

      <div class="field-row">
        <label class="field-label field-label--required" for="rejection-reason">修改原因</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'rejection-reason' }"
          v-model:value="reason"
          placeholder="说明哪里不对、应改成什么"
          :autosize="{ minRows: 2, maxRows: 5 }"
        />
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
          保存修改
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'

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
  gap: var(--pm-gap-8);
  color: var(--pm-ink);
  font-size: var(--pm-text-body);
  line-height: 1.5;
}
.corr-target-title { font-weight: 500; }
.corr-target-sub {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.corr-summary {
  margin: var(--pm-gap-4) 0 var(--pm-gap-8);
}
.corr-datetime { width: 14rem; max-width: 100%; }
</style>
