<template>
  <!--
    复验弹窗：工单从「待确认」到「已关闭」/「处理中」。

    为什么单独一个组件：复验入口有两个地方（看板卡片、验收页的待复验工单），
    逻辑一样但界面不同 —— 看板卡片上没有空间放表单，验收页这块是列表。
    所以表单抽到这里，两边共用。

    不通过必须填原因：服务端也会拦（CommandError → 400），
    但前端先拦一遍，用户不用等一个来回才知道少填了什么。
  -->
  <YzModal
    :show="show"
    :title="passed ? '复验通过' : '复验不通过'"
    :mask-closable="!busy"
    :closable="!busy"
    :initial-focus="passed ? '' : '#vf-reason'"
    width="min(520px, 94vw)"
    @update:show="onUpdateShow"
  >
    <div v-if="item" class="vf">
      <div class="vf-target">
        <span class="vf-code tabular-nums">{{ item.code || '—' }}</span>
        <span class="vf-title">{{ item.title }}</span>
      </div>
      <p class="yz-note vf-note">
        {{
          passed
            ? '通过后这张工单就关闭了。如果还有问题，选「不通过」打回给研发。'
            : '打回后这张工单回到「处理中」，研发继续改。必须写清楚哪里不对。'
        }}
      </p>

      <div v-if="!passed" class="yz-field-row vf-field">
        <label class="yz-field-label yz-field-label--required" for="vf-reason">哪里不对</label>
        <YzInput
          id="vf-reason"
          v-model="reason"
          type="textarea"
          placeholder="说清现象与期望，研发照着能改"
          :autosize="{ minRows: 3, maxRows: 6 }"
          :disabled="busy"
          aria-required="true"
          :status="error ? 'error' : undefined"
        />
        <p v-if="error" class="yz-field__error" role="alert">{{ error }}</p>
      </div>
    </div>

    <template #footer>
      <div class="vf-actions">
        <YzButton :disabled="busy" @click="close">取消</YzButton>
        <YzButton
          :variant="passed ? 'primary' : 'danger'"
          :loading="busy"
          :disabled="!passed && !reason.trim()"
          @click="submit"
        >
          {{ passed ? '确认通过' : '打回研发' }}
        </YzButton>
      </div>
    </template>
  </YzModal>
</template>

<script setup>
import { ref, watch } from 'vue'
import api from '../api/index.js'
import { notify } from '../feedback.js'
import YzModal from './ui/YzModal.vue'
import YzButton from './ui/YzButton.vue'
import YzInput from './ui/YzInput.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  item: { type: Object, default: null },
  /** 通过还是打回。true = 通过，false = 打回（要填原因）。 */
  passed: { type: Boolean, default: true },
})
const emit = defineEmits(['update:show', 'done'])

const reason = ref('')
const busy = ref(false)
const error = ref('')

watch(
  () => props.show,
  (v) => {
    if (v) {
      reason.value = ''
      error.value = ''
    }
  }
)

function close() {
  if (busy.value) return
  emit('update:show', false)
}

function onUpdateShow(v) {
  if (!v) close()
}

async function submit() {
  if (busy.value || !props.item) return
  if (!props.passed && !reason.value.trim()) {
    error.value = '打回必须写清楚哪里不对'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await api.verifyFollowUp(props.item.id, {
      passed: props.passed,
      reason: props.passed ? '' : reason.value.trim(),
    })
    notify.success(props.passed ? '复验通过，工单已关闭' : '已打回给研发')
    emit('update:show', false)
    emit('done')
  } catch (e) {
    error.value = e?.detail || e?.message || '操作失败'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.vf {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.vf-target {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.vf-code {
  flex: none;
  color: var(--yz-ink-ghost);
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
}
.vf-title {
  font-weight: 600;
  color: var(--yz-ink);
}
/* 说明文字用最淡一档：它是背景信息，不该跟标题抢注意力 */
.vf-note {
  margin: 0;
  line-height: 1.6;
}
.vf-field {
  margin-bottom: 0;
}
.vf-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}
</style>
