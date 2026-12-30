<script setup>
/**
 * 改成员信息弹窗。
 *
 * 飞书账号总是传字符串：`""` = 解绑，不改时传原值（后端对比后 no-op）。
 * 这条约定跟「改信息」绑定，留在本组件里。
 */
import { reactive, ref, watch } from 'vue'
import api from '../../api/index.js'
import { errorText, notify } from '../../feedback.js'
import { ROLE_LABELS } from '../../terms.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzInput from '../../components/ui/YzInput.vue'
import YzModal from '../../components/ui/YzModal.vue'
import YzSelect from '../../components/ui/YzSelect.vue'
import FeishuMark from '../../components/FeishuMark.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 要改的那一行（列表直接把 row 传进来） */
  user: { type: Object, default: null },
})

const emit = defineEmits(['update:show', 'saved'])

const roleOptions = [
  { label: ROLE_LABELS.dev, value: 'dev' },
  { label: ROLE_LABELS.product, value: 'product' },
  { label: ROLE_LABELS.qa, value: 'qa' },
  { label: ROLE_LABELS.admin, value: 'admin' },
]

const form = reactive({ name: '', role: 'dev', team: '', feishu_open_id: '' })
const formError = ref('')
const submitting = ref(false)

function onUpdateShow(v) {
  if (!v && submitting.value) return
  emit('update:show', v)
}

watch(
  () => props.show,
  (open) => {
    if (!open || !props.user) return
    const row = props.user
    form.name = row.name
    form.role = row.role
    form.team = row.team || ''
    form.feishu_open_id = row.feishu_open_id || ''
    formError.value = ''
  }
)

async function submit() {
  if (submitting.value || !props.user) return
  formError.value = ''
  submitting.value = true
  try {
    await api.updateUser(props.user.id, {
      name: form.name.trim(),
      role: form.role,
      team: form.team.trim(),
      // 总是传字符串："" = 解绑；不改时传原值，后端对比后 no-op
      feishu_open_id: form.feishu_open_id.trim(),
    })
    emit('update:show', false)
    notify.success('已保存')
    emit('saved')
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
    title="改成员信息"
    description="改角色等于改权限，只有管理员该动。"
    width="min(520px, 92vw)"
    @update:show="onUpdateShow"
  >
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="edit-name">姓名</label>
      <YzInput
        id="edit-name"
        v-model="form.name"
        aria-required="true"
        placeholder="如：李四"
      />
    </div>
    <div class="yz-field-row">
      <span class="yz-field-label yz-field-label--required">角色</span>
      <YzSelect
        v-model="form.role"
        :options="roleOptions"
        aria-label="修改角色"
      />
      <p class="yz-field-hint">改角色等于改权限，只有管理员该动</p>
    </div>
    <div class="yz-field-grid">
      <div class="yz-field-row">
        <label class="yz-field-label" for="edit-team">团队</label>
        <YzInput id="edit-team" v-model="form.team" placeholder="如：后端组" />
      </div>
      <div class="yz-field-row">
        <label class="yz-field-label" for="edit-feishu">
          <FeishuMark :size="13" />
          飞书账号
        </label>
        <YzInput id="edit-feishu" v-model="form.feishu_open_id" placeholder="如 ou_xxx" />
      </div>
    </div>
    <p class="yz-field-hint">清空飞书账号＝不绑定，那他就只能用账号密码登录</p>
    <p v-if="formError" class="yz-field__error" role="alert">{{ formError }}</p>

    <template #footer>
      <YzButton :disabled="submitting" @click="onUpdateShow(false)">取消</YzButton>
      <YzButton
        variant="primary"
        :loading="submitting"
        :disabled="submitting"
        @click="submit"
      >
        保存
      </YzButton>
    </template>
  </YzModal>
</template>
