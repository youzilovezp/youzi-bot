<script setup>
/**
 * 重置密码弹窗。
 *
 * 只做一件事：把某人的密码换掉并让他的会话失效。
 */
import { ref, watch } from 'vue'
import api from '../../api/index.js'
import { errorText, notify } from '../../feedback.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzInput from '../../components/ui/YzInput.vue'
import YzModal from '../../components/ui/YzModal.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 要重置的那一行 */
  user: { type: Object, default: null },
})

const emit = defineEmits(['update:show', 'done'])

const password = ref('')
const formError = ref('')
const submitting = ref(false)

function onUpdateShow(v) {
  if (!v && submitting.value) return
  emit('update:show', v)
}

watch(
  () => props.show,
  (open) => {
    if (!open) return
    password.value = ''
    formError.value = ''
  }
)

async function submit() {
  if (submitting.value || !props.user) return
  formError.value = ''
  if (!password.value) {
    formError.value = '新密码不能为空'
    return
  }
  submitting.value = true
  try {
    await api.resetPassword(props.user.id, { new_password: password.value })
    emit('update:show', false)
    notify.success(`已重置「${props.user.name}」的密码`)
    emit('done')
  } catch (e) {
    formError.value = errorText(e)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!submitting"
    title="重置密码"
    description="重置后对方的登录会话会立即失效。"
    width="min(440px, 92vw)"
    @update:show="onUpdateShow"
  >
    <p class="yz-note">
      重置后对方的登录会话会立即失效，需要用新密码重新登录。
    </p>
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="reset-password">新密码</label>
      <YzInput
        id="reset-password"
        v-model="password"
        type="password"
        show-password-on="click"
        aria-required="true"
        placeholder="至少 6 位"
      />
      <p class="yz-field-hint">把新密码告诉本人</p>
    </div>
    <p v-if="formError" class="yz-field__error" role="alert">{{ formError }}</p>

    <template #footer>
      <YzButton :disabled="submitting" @click="onUpdateShow(false)">取消</YzButton>
      <YzButton
        variant="primary"
        :loading="submitting"
        :disabled="submitting"
        @click="submit"
      >
        重置密码
      </YzButton>
    </template>
  </YzModal>
</template>
