<template>
  <!-- 管理员修改记录弹窗：责任归属 / 严重度 / 修复时间 / 验收通过时间。
       原记录不覆盖（服务端写 supersedes 链），修改原因必填。 -->
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    title="修改记录"
    width="min(620px, 94vw)"
    initial-focus="#correct-reason"
    @update:show="onUpdateShow"
  >
    <div v-if="target" class="corr-target">
      <span v-if="target.code" class="corr-target-code tabular-nums">{{ target.code }}</span>
      <span class="corr-target-title">{{ target.title }}</span>
    </div>

    <fieldset class="corr-fields">
      <legend class="sr-only">要修改的字段</legend>
      <YzCheckbox
        :checked="picked.responsibility"
        aria-label="修改责任归属"
        @update:checked="(v) => setPick('responsibility', v)"
      >
        责任归属
      </YzCheckbox>
      <YzCheckbox
        :checked="picked.severity"
        aria-label="修改严重度"
        @update:checked="(v) => setPick('severity', v)"
      >
        严重度
      </YzCheckbox>
      <YzCheckbox
        :checked="picked.resolved_at"
        aria-label="修改修复时间"
        @update:checked="(v) => setPick('resolved_at', v)"
      >
        修复时间
      </YzCheckbox>
      <YzCheckbox
        :checked="picked.verified_at"
        aria-label="修改验收通过时间"
        @update:checked="(v) => setPick('verified_at', v)"
      >
        验收通过时间
      </YzCheckbox>
    </fieldset>

    <div v-if="picked.responsibility" class="yz-field-row">
      <span class="yz-field-label">新的责任归属</span>
      <div class="corr-select">
        <YzSelect
          v-model="values.responsibility"
          :options="responsibilityOptions"
          aria-label="新的责任归属"
        />
      </div>
    </div>

    <div v-if="picked.severity" class="yz-field-row">
      <span class="yz-field-label">新的严重度</span>
      <div class="corr-select">
        <YzSelect
          v-model="values.severity"
          :options="severityOptions"
          aria-label="新的严重度"
        />
      </div>
    </div>

    <div v-if="picked.resolved_at" class="yz-field-row">
      <span class="yz-field-label">新的修复时间</span>
      <div class="corr-datetime">
        <YzDatePicker
          v-model="values.resolved_at"
          mode="datetime"
          format="yyyy-MM-dd HH:mm"
          aria-label="新的修复时间"
          placeholder="选择日期和时间"
          clearable
        />
      </div>
      <p class="yz-field-hint">当前：{{ currentText(target?.resolved_at) }}</p>
    </div>

    <div v-if="picked.verified_at" class="yz-field-row">
      <span class="yz-field-label">新的验收通过时间</span>
      <div class="corr-datetime">
        <YzDatePicker
          v-model="values.verified_at"
          mode="datetime"
          format="yyyy-MM-dd HH:mm"
          aria-label="新的验收通过时间"
          placeholder="选择日期和时间"
          clearable
        />
      </div>
      <p class="yz-field-hint">当前：{{ currentText(target?.verified_at) }}</p>
    </div>

    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="correct-reason">修改原因</label>
      <YzInput
        id="correct-reason"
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
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'
import YzSelect from './ui/YzSelect.vue'
import YzCheckbox from './ui/YzCheckbox.vue'
import YzDatePicker from './ui/YzDatePicker.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  target: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'corrected'])

const FIELD_LABELS = {
  resolved_at: '修复时间',
  verified_at: '验收通过时间',
}

const reason = ref('')
const error = ref('')
const submitting = ref(false)
const liveMessage = ref('')

const picked = reactive({
  responsibility: false,
  severity: false,
  resolved_at: false,
  verified_at: false,
})
const values = reactive({
  responsibility: '研发',
  severity: 'P1',
  resolved_at: null,
  verified_at: null,
})

const responsibilityOptions = ['研发', '需求', '环境', '第三方'].map((v) => ({
  label: v,
  value: v,
}))

const severityOptions = ['P0', 'P1', 'P2', 'P3'].map((v) => ({
  label: v,
  value: v,
}))

const pickedCount = computed(() => Object.values(picked).filter(Boolean).length)

/** 填过内容就禁用 Esc 关闭，避免丢掉已填的修改 */
const hasContent = computed(() => Boolean(reason.value.trim()) || pickedCount.value > 0)

function setPick(key, v) {
  picked[key] = v
  error.value = ''
}

function onUpdateShow(v) {
  emit('update:show', v)
}

function toTs(iso) {
  if (!iso) return null
  const t = new Date(iso).getTime()
  return Number.isNaN(t) ? null : t
}

function currentText(iso) {
  return iso ? formatDateTime(iso) : '未记录'
}

// 打开时预填当前值
watch(
  () => [props.show, props.target],
  () => {
    if (!props.show || !props.target) return
    reason.value = ''
    error.value = ''
    liveMessage.value = ''
    picked.responsibility = false
    picked.severity = false
    picked.resolved_at = false
    picked.verified_at = false
    values.responsibility = props.target.responsibility || '研发'
    values.severity = props.target.severity || 'P1'
    values.resolved_at = toTs(props.target.resolved_at)
    values.verified_at = toTs(props.target.verified_at)
  },
  { immediate: true }
)

async function submit() {
  if (submitting.value) return
  error.value = ''

  if (pickedCount.value === 0) {
    error.value = '请选择要修改的字段'
    return
  }
  if (!reason.value.trim()) {
    error.value = '请填写修改原因'
    liveMessage.value = '修改原因必填'
    return
  }

  const corrected_fields = {}
  if (picked.responsibility) corrected_fields.responsibility = values.responsibility
  if (picked.severity) corrected_fields.severity = values.severity
  for (const key of ['resolved_at', 'verified_at']) {
    if (!picked[key]) continue
    const ts = values[key]
    if (ts == null) {
      error.value = `请选择新的${FIELD_LABELS[key]}`
      liveMessage.value = error.value
      return
    }
    corrected_fields[key] = new Date(ts).toISOString()
  }

  submitting.value = true
  try {
    const res = await api.correctFollowUp(props.target.id, {
      corrected_fields,
      reason: reason.value.trim(),
    })
    notify.success('已修改')
    emit('update:show', false)
    emit('corrected', res)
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
  margin: 0 0 0.25rem;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  line-height: 1.5;
}
.corr-target-code {
  flex: none;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  font-family: var(--yz-font-mono);
}
.corr-target-title {
  font-weight: 500;
  word-break: break-word;
}
.corr-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-control);
  padding: 0.625rem 0.75rem;
  margin: 0.625rem 0 1rem;
}
/* 宽度挂在包裹层：YzSelect / YzDatePicker 的根是 Reka 的 Root（不渲染 DOM），
   class 落不到可见的触发器上 */
.corr-select { width: 14rem; max-width: 100%; }
.corr-datetime { width: 14rem; max-width: 100%; }
</style>
