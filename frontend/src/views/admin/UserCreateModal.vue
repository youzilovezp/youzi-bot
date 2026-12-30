<script setup>
/**
 * 新建账号弹窗。
 *
 * 表单状态与提交都收在这里（原来和列表、三个弹窗挤在一个 589 行的文件里）：
 * 建号的校验顺序、trim 规则、失败时把服务端原因原样摆出来 ——
 * 这些只跟「建号」这一件事有关，列表页不该知道。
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
})

const emit = defineEmits(['update:show', 'created'])

// 角色选项：label 走 terms.js 的 ROLE_LABELS，保证全站一个说法
// （之前这里写的是「Lead」，通知页写的是「Lead」，侧栏写的是「管理员」，
// 同一个角色三个叫法）。
const roleOptions = [
  { label: ROLE_LABELS.dev, value: 'dev' },
  { label: ROLE_LABELS.product, value: 'product' },
  { label: ROLE_LABELS.qa, value: 'qa' },
  { label: ROLE_LABELS.admin, value: 'admin' },
]

const form = reactive({
  name: '',
  username: '',
  password: '',
  role: 'dev',
  team: '',
  feishu_open_id: '',
})
const formError = ref('')
const submitting = ref(false)

function reset() {
  form.name = ''
  form.username = ''
  form.password = ''
  form.role = 'dev'
  form.team = ''
  form.feishu_open_id = ''
  formError.value = ''
}

function onUpdateShow(v) {
  if (!v && submitting.value) return
  emit('update:show', v)
}

// 每次打开都从空白开始：上一次填了一半 / 报错留在框里的东西不该带到下一次
watch(
  () => props.show,
  (open) => {
    if (open) reset()
  }
)

async function submit() {
  if (submitting.value) return
  formError.value = ''
  if (!form.name.trim()) {
    formError.value = '姓名不能为空'
    return
  }
  if (!form.username.trim()) {
    formError.value = '账号不能为空'
    return
  }
  if (!form.password) {
    formError.value = '密码不能为空'
    return
  }
  submitting.value = true
  try {
    await api.createUser({
      name: form.name.trim(),
      username: form.username.trim(),
      password: form.password,
      role: form.role,
      team: form.team.trim() || null,
      feishu_open_id: form.feishu_open_id.trim() || null,
    })
    emit('update:show', false)
    notify.success(`已建好账号：${form.name.trim()}`)
    emit('created')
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
    title="新建账号"
    description="新建后把账号和初始密码发给本人。"
    width="min(520px, 92vw)"
    @update:show="onUpdateShow"
  >
    <p class="yz-note">
      新建后把账号和初始密码发给本人。
    </p>
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="new-name">姓名</label>
      <YzInput
        id="new-name"
        v-model="form.name"
        aria-required="true"
        placeholder="如：李四"
      />
    </div>
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="new-username">登录账号</label>
      <YzInput
        id="new-username"
        v-model="form.username"
        aria-required="true"
        placeholder="用英文字母，如 lisi"
      />
      <p class="yz-field-hint">登录名需唯一</p>
    </div>
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="new-password">初始密码</label>
      <YzInput
        id="new-password"
        v-model="form.password"
        type="password"
        show-password-on="click"
        aria-required="true"
        placeholder="至少 6 位"
      />
      <p class="yz-field-hint">建议本人登录后修改</p>
    </div>
    <div class="yz-field-row">
      <span class="yz-field-label yz-field-label--required">角色</span>
      <YzSelect
        v-model="form.role"
        :options="roleOptions"
        aria-label="新建角色"
      />
      <p class="yz-field-hint">角色决定权限范围</p>
    </div>
    <div class="yz-field-grid">
      <div class="yz-field-row">
        <label class="yz-field-label" for="new-team">团队</label>
        <YzInput id="new-team" v-model="form.team" placeholder="如：后端组" />
      </div>
      <div class="yz-field-row">
        <label class="yz-field-label" for="new-feishu">
          <FeishuMark :size="13" />
          飞书账号
        </label>
        <YzInput id="new-feishu" v-model="form.feishu_open_id" placeholder="如 ou_xxx" />
      </div>
    </div>
    <p class="yz-field-hint">绑定飞书账号后可用飞书登录；留空则仅用账号密码登录</p>
    <p v-if="formError" class="yz-field__error" role="alert">{{ formError }}</p>

    <template #footer>
      <YzButton :disabled="submitting" @click="onUpdateShow(false)">取消</YzButton>
      <YzButton
        variant="primary"
        :loading="submitting"
        :disabled="submitting"
        @click="submit"
      >
        开好账号
      </YzButton>
    </template>
  </YzModal>
</template>
