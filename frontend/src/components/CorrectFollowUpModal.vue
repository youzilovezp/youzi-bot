<template>
  <!-- lead 纠错弹窗：改责任归属 / 严重度 / 业绩时间戳，必须填理由。

       对应 docs/01 §3.5「不可变与纠错」：
         - 不覆盖原值（服务端写新记录 + superseded_by）
         - 仅 lead，且必须填理由
       界面层只负责收集「要改什么 + 新值 + 理由」，真正的落库与留痕在服务端。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    @update:show="onUpdateShow"
  >
    <n-card title="纠错" style="width: min(620px, 94vw)">
      <div class="note">
        纠错不覆盖原值：原记录保留，另写一条新记录并标记「已被纠错取代」，
        同时留审计（含理由）。只有 lead 能纠错。
      </div>

      <div v-if="target" class="note" style="margin: 6px 0">
        工单：<b>{{ target.title }}</b>
        <span v-if="target.project_name">（{{ target.project_name }}）</span>
      </div>

      <!-- 要改的字段 -->
      <fieldset class="fields">
        <legend class="sr-only">选择要纠错的字段</legend>
        <n-checkbox
          :checked="picked.responsibility"
          aria-label="纠错责任归属"
          @update:checked="(v) => setPick('responsibility', v)"
        >
          责任归属
        </n-checkbox>
        <n-checkbox
          :checked="picked.severity"
          aria-label="纠错严重度"
          @update:checked="(v) => setPick('severity', v)"
        >
          严重度
        </n-checkbox>
        <n-checkbox
          :checked="picked.resolved_at"
          aria-label="纠错修复时间"
          @update:checked="(v) => setPick('resolved_at', v)"
        >
          修复时间（resolved_at）
        </n-checkbox>
        <n-checkbox
          :checked="picked.verified_at"
          aria-label="纠错验证时间"
          @update:checked="(v) => setPick('verified_at', v)"
        >
          验证时间（verified_at）
        </n-checkbox>
      </fieldset>

      <!-- 新值 -->
      <div v-if="picked.responsibility" class="field-row">
        <!-- n-select 没有原生 input id，label[for] 会指向不存在的元素；
             改用 span + aria-label（可访问名由 aria-label 提供） -->
        <span class="field-label">新的责任归属</span>
        <n-select
          v-model:value="values.responsibility"
          :options="responsibilityOptions"
          aria-label="新的责任归属"
          style="width: 220px"
        />
      </div>

      <div v-if="picked.severity" class="field-row">
        <span class="field-label">新的严重度</span>
        <n-select
          v-model:value="values.severity"
          :options="severityOptions"
          aria-label="新的严重度"
          style="width: 220px"
        />
      </div>

      <div v-if="picked.resolved_at" class="field-row">
        <label class="field-label" for="correct-resolved-at">新的修复时间</label>
        <n-input
          :input-props="{ id: 'correct-resolved-at' }"
          v-model:value="values.resolved_at"
          placeholder="2026-12-19 14:30"
        />
        <div class="note" style="margin: 2px 0 0">
          格式 <code>YYYY-MM-DD HH:MM</code>（本地时间）。原值：{{ target?.resolved_at || '空' }}
        </div>
      </div>

      <div v-if="picked.verified_at" class="field-row">
        <label class="field-label" for="correct-verified-at">新的验证时间</label>
        <n-input
          :input-props="{ id: 'correct-verified-at' }"
          v-model:value="values.verified_at"
          placeholder="2026-12-19 15:00"
        />
        <div class="note" style="margin: 2px 0 0">
          格式 <code>YYYY-MM-DD HH:MM</code>（本地时间）。原值：{{ target?.verified_at || '空' }}
        </div>
      </div>

      <!-- 理由（必填） -->
      <div class="field-row">
        <label class="field-label" for="correct-reason">纠错理由（必填）</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'correct-reason' }"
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
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'

const props = defineProps({
  show: { type: Boolean, default: false },
  target: { type: Object, default: null },
})
const emit = defineEmits(['update:show', 'corrected'])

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
  resolved_at: '',
  verified_at: '',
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

/**
 * 有没有填过内容。填了就禁 Esc 关闭：纠错理由是必填的审计依据，
 * 按 Esc 静默丢掉它（连同已选的字段）等于悄悄改数据。
 * 空的时候 Esc 照常能关。
 */
const hasContent = computed(() => Boolean(reason.value.trim()) || pickedCount.value > 0)

function setPick(key, v) {
  picked[key] = v
  error.value = ''
}

function onUpdateShow(v) {
  emit('update:show', v)
}

// 打开时预填当前值：纠错是「改这个值」，不是「填一个空白」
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
    values.resolved_at = props.target.resolved_at || ''
    values.verified_at = props.target.verified_at || ''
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

  if (pickedCount.value === 0) {
    error.value = '至少选一个要纠错的字段'
    return
  }
  if (!reason.value.trim()) {
    error.value = '必须填写纠错理由'
    liveMessage.value = '纠错理由必填'
    return
  }

  const corrected_fields = {}
  if (picked.responsibility) corrected_fields.responsibility = values.responsibility
  if (picked.severity) corrected_fields.severity = values.severity
  for (const key of ['resolved_at', 'verified_at']) {
    if (!picked[key]) continue
    const iso = parseLocalTime(values[key])
    if (!iso) {
      error.value = `时间格式不对：${values[key]}（应为 YYYY-MM-DD HH:MM）`
      return
    }
    corrected_fields[key] = iso
  }

  submitting.value = true
  try {
    await api.correctFollowUp(props.target.id, {
      corrected_fields,
      reason: reason.value.trim(),
    })
    notify.success('纠错已记录（原值保留）')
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
.fields {
  display: flex;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
  border: 1px solid var(--pm-line);
  border-radius: 4px;
  padding: var(--pm-gap-10) var(--pm-gap-12);
  margin: var(--pm-gap-10) 0;
}
.field-row {
  margin: var(--pm-gap-10) 0;
}
</style>
