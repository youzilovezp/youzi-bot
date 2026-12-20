<template>
  <!-- lead 纠打回时间：改 rejections.rejected_at（业绩字段，必须填理由）。

       为什么单独一个弹窗：rejected_at 在 rejections 表上，不在 follow_ups 上。
       它是「被打回轮次 / 打回问题数」所有时间窗口的口径输入，改错会连带
       影响指标（docs/01 §3.5、docs/11）。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    @update:show="onUpdateShow"
  >
    <n-card title="纠打回时间" style="width: min(520px, 94vw)">
      <div class="note">
        打回时间是业绩字段：所有「被打回轮次 / 打回问题数」的时间窗口都以它为准。
        纠错会改写时间并留审计（含理由），只有 lead 能做。
      </div>

      <div v-if="target" class="note" style="margin: 6px 0">
        第 {{ target.round_no }} 轮打回
        <span v-if="target.project_name">（{{ target.project_name }}）</span>
        <span v-if="target.summary">：{{ target.summary }}</span>
      </div>

      <div class="field-row">
        <label class="field-label" for="rejection-time">新的打回时间</label>
        <n-input
          :input-props="{ id: 'rejection-time' }"
          v-model:value="newTime"
          placeholder="2026-12-19 14:30"
        />
        <div class="note" style="margin: 2px 0 0">
          格式 <code>YYYY-MM-DD HH:MM</code>（本地时间）。原值：{{ originalText }}
        </div>
      </div>

      <div class="field-row">
        <label class="field-label" for="rejection-reason">纠错理由（必填）</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'rejection-reason' }"
          v-model:value="reason"
          placeholder="写清为什么改，原口径错在哪"
          :autosize="{ minRows: 2, maxRows: 5 }"
        />
      </div>

      <div v-if="error" class="field-error" role="alert">{{ error }}</div>
      <div class="sr-only" role="status" aria-live="polite">{{ liveMessage }}</div>

      <n-space style="margin-top: 12px">
        <n-button
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submit"
        >
          提交纠错
        </n-button>
        <n-button :disabled="submitting" @click="onUpdateShow(false)">取消</n-button>
      </n-space>
    </n-card>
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

const newTime = ref('')
const reason = ref('')
const error = ref('')
const submitting = ref(false)
const liveMessage = ref('')

const originalText = computed(() => formatDateTime(props.target?.rejected_at) || '空')

/**
 * 有没有填过内容。填了就禁 Esc 关闭：纠错理由是必填的审计依据，
 * 按 Esc 静默丢掉它（连同新填的时间）等于悄悄改数据。
 * 空的时候 Esc 照常能关。
 *
 * 时间是**预填原值**的，所以不能拿「非空」当判据 —— 那会让 Esc 永远
 * 关不掉。这里跟预填值比：没改过就是没填过。
 */
const hasContent = computed(
  () => Boolean(reason.value.trim()) || Boolean(newTime.value.trim() && newTime.value !== prefilledTime.value)
)

/** 打开时预填的原时间：用来判断用户有没有真的改过它 */
const prefilledTime = ref('')

function onUpdateShow(v) {
  emit('update:show', v)
}

watch(
  () => [props.show, props.target],
  () => {
    if (!props.show || !props.target) return
    reason.value = ''
    error.value = ''
    liveMessage.value = ''
    // 预填原时间（改这个值，不是填空白）
    const t = props.target.rejected_at
    newTime.value = t ? formatDateTime(t).replace('T', ' ').slice(0, 16) : ''
    prefilledTime.value = newTime.value
  },
  { immediate: true }
)

/** "2026-12-19 14:30" → 本地时区 ISO（带时区偏移） */
function parseLocalTime(text) {
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/.exec(text.trim())
  if (!m) return null
  const [, y, mo, d, h, mi, s] = m
  const dt = new Date(
    Number(y),
    Number(mo) - 1,
    Number(d),
    Number(h),
    Number(mi),
    Number(s || 0)
  )
  if (Number.isNaN(dt.getTime())) return null
  return dt.toISOString()
}

async function submit() {
  if (submitting.value) return
  error.value = ''
  if (!reason.value.trim()) {
    error.value = '必须填写纠错理由'
    liveMessage.value = '纠错理由必填'
    return
  }
  const iso = parseLocalTime(newTime.value)
  if (!iso) {
    error.value = `时间格式不对：${newTime.value}（应为 YYYY-MM-DD HH:MM）`
    return
  }
  submitting.value = true
  try {
    await api.correctRejectionTime(props.target.id, {
      rejected_at: iso,
      reason: reason.value.trim(),
    })
    notify.success('打回时间已纠错（已留审计）')
    emit('update:show', false)
    emit('corrected')
  } catch (e) {
    error.value = errorText(e)
    liveMessage.value = error.value
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.field-row {
  margin: var(--pm-gap-10) 0;
}
</style>
