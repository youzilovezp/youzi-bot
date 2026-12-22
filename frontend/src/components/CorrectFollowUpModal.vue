<template>
  <!-- 管理员改记录弹窗：改谁负责 / 严重度 / 修好和验收的时间，必须填原因。

       对应 docs/01 §3.5「不可变与纠错」：
         - 不覆盖原值（服务端写新记录 + superseded_by）
         - 仅管理员，且必须填理由
       界面层只负责收集「要改什么 + 新值 + 理由」，真正的落库与留痕在服务端。 -->
  <n-modal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    preset="card"
    :bordered="false"
    title="改这条记录"
    class="pm-modal"
    :style="{ width: 'min(620px, 94vw)' }"
    @update:show="onUpdateShow"
  >
      <div class="note">
        改错了的东西可以改成对的。原记录不会消失，修改原因必须填，所以能查到是谁、什么时候、为什么改的。
      </div>

      <div v-if="target" class="note note--tight">
        问题：<b>{{ target.title }}</b>
        <span v-if="target.project_name">（{{ target.project_name }}）</span>
      </div>

      <!-- 要改的字段 -->
      <fieldset class="fields">
        <legend class="sr-only">选择要改的内容</legend>
        <n-checkbox
          :checked="picked.responsibility"
          aria-label="修改问题出在谁身上"
          @update:checked="(v) => setPick('responsibility', v)"
        >
          问题出在谁身上
        </n-checkbox>
        <n-checkbox
          :checked="picked.severity"
          aria-label="修改严重度"
          @update:checked="(v) => setPick('severity', v)"
        >
          严重度
        </n-checkbox>
        <n-checkbox
          :checked="picked.resolved_at"
          aria-label="修改修好的时间"
          @update:checked="(v) => setPick('resolved_at', v)"
        >
          修好的时间
        </n-checkbox>
        <n-checkbox
          :checked="picked.verified_at"
          aria-label="修改验收通过的时间"
          @update:checked="(v) => setPick('verified_at', v)"
        >
          验收通过的时间
        </n-checkbox>
      </fieldset>

      <!-- 新值 -->
      <div v-if="picked.responsibility" class="field-row">
        <!-- n-select 没有原生 input id，label[for] 会指向不存在的元素；
             改用 span + aria-label（可访问名由 aria-label 提供） -->
        <span class="field-label">改成谁负责</span>
        <n-select
          v-model:value="values.responsibility"
          :options="responsibilityOptions"
          aria-label="改成谁负责"
          class="corr-select"
        />
      </div>

      <div v-if="picked.severity" class="field-row">
        <span class="field-label">改成严重度</span>
        <n-select
          v-model:value="values.severity"
          :options="severityOptions"
          aria-label="改成严重度"
          class="corr-select"
        />
      </div>

      <div v-if="picked.resolved_at" class="field-row">
        <label class="field-label" for="correct-resolved-at">修好的时间改成</label>
        <n-input
          :input-props="{ id: 'correct-resolved-at' }"
          v-model:value="values.resolved_at"
          placeholder="2026-12-19 14:30"
        />
        <p class="field-hint">现在记的是 {{ formatDateTime(target?.resolved_at) }}</p>
      </div>

      <div v-if="picked.verified_at" class="field-row">
        <label class="field-label" for="correct-verified-at">验收通过的时间改成</label>
        <n-input
          :input-props="{ id: 'correct-verified-at' }"
          v-model:value="values.verified_at"
          placeholder="2026-12-19 15:00"
        />
        <p class="field-hint">现在记的是 {{ formatDateTime(target?.verified_at) }}</p>
      </div>

      <!-- 理由（必填） -->
      <div class="field-row">
        <label class="field-label field-label--required" for="correct-reason">为什么改</label>
        <n-input
          type="textarea"
          :input-props="{ id: 'correct-reason' }"
          v-model:value="reason"
          placeholder="写清原来哪里错了、现在改成什么，如：实际是昨天修好的，日期填错了"
          :autosize="{ minRows: 2, maxRows: 5 }"
        />
        <p class="field-hint">这条会记下来，事后查得到谁改的、为什么改</p>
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
          确认修改
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'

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
    values.resolved_at = toLocalInput(props.target.resolved_at)
    values.verified_at = toLocalInput(props.target.verified_at)
  },
  { immediate: true }
)

/** 后端 ISO 字符串转本地 `YYYY-MM-DD HH:mm`：预填值直接提交也能过 parseLocalTime */
function toLocalInput(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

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
    error.value = '至少选一项要改的内容'
    return
  }
  if (!reason.value.trim()) {
    error.value = '必须写清楚为什么改'
    liveMessage.value = '修改原因必填'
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
    const res = await api.correctFollowUp(props.target.id, {
      corrected_fields,
      reason: reason.value.trim(),
    })
    notify.success('已修改，原记录保留')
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
.fields {
  display: flex;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  padding: var(--pm-gap-10) var(--pm-gap-12);
  margin: var(--pm-gap-10) 0;
}
.corr-select { width: 14rem; max-width: 100%; }
.note--tight { margin: var(--pm-gap-6) 0 0; }
</style>
