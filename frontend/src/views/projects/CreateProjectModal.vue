<script setup>
/**
 * 新建项目弹窗。
 *
 * 抽出来是因为「填了一半误触关闭要二次确认」这套逻辑与列表本身无关，
 * 而且 Projects.vue 超了 500 行守则。
 */
import { computed, reactive, ref, watch } from 'vue'
import api from '../../api/index.js'
import { confirm, notify } from '../../feedback.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzInput from '../../components/ui/YzInput.vue'
import YzModal from '../../components/ui/YzModal.vue'
import YzSelect from '../../components/ui/YzSelect.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  /** 全部启用成员：任何人都可以当负责人（不限 pm 角色） */
  users: { type: Array, default: () => [] },
  /** 我能用的空间 */
  spaces: { type: Array, default: () => [] },
  meName: { type: String, default: '' },
})

const emit = defineEmits(['update:show', 'created'])

const submitting = ref(false)
const formError = ref('')
const form = reactive({ name: '', description: '', pm_id: null, space_id: null })

const pmOptions = computed(() => props.users.map((u) => ({ label: u.name, value: u.id })))
const spaceOptions = computed(() => props.spaces.map((s) => ({ label: s.name, value: s.id })))

const hasContent = computed(
  () => Boolean(form.name.trim() || form.description.trim() || form.pm_id || form.space_id)
)

watch(
  () => props.show,
  (open) => {
    if (!open) return
    form.name = ''
    form.description = ''
    form.pm_id = null
    form.space_id = null
    formError.value = ''
  }
)

function validate() {
  const name = form.name.trim()
  if (!name) {
    formError.value = '项目名不能为空'
    return false
  }
  if (name.length > 200) {
    formError.value = `项目名过长（${name.length} 字，上限 200）`
    return false
  }
  formError.value = ''
  return true
}

async function submit() {
  if (submitting.value) return
  if (!validate()) return
  submitting.value = true
  try {
    await api.createProject({
      name: form.name.trim(),
      description: form.description || null,
      pm_id: form.pm_id || null,
      space_id: form.space_id || null,
    })
    emit('update:show', false)
    notify.success('项目已创建')
    emit('created')
  } catch (e) {
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

/** 填了内容再关：先问一句，别让用户白填（maskClosable=false 已经挡掉误触遮罩） */
async function requestClose() {
  if (hasContent.value) {
    const ok = await confirm({
      title: '放弃填写的内容？',
      content: '项目还没有创建，关闭后已填内容不会保留。',
      positiveText: '关闭',
      negativeText: '继续填写',
    })
    if (!ok) return
  }
  emit('update:show', false)
}

function onUpdateShow(v) {
  if (v) return
  requestClose()
}
</script>

<template>
  <YzModal
    :show="show"
    :mask-closable="false"
    :close-on-esc="!hasContent"
    title="新建项目"
    description="建完项目还要在「概览」里指派研发，研发才能提交验收。"
    width="min(560px, 94vw)"
    @update:show="onUpdateShow"
  >
    <div class="yz-field-row">
      <label class="yz-field-label yz-field-label--required" for="new-project-name">项目名</label>
      <YzInput
        id="new-project-name"
        v-model="form.name"
        aria-required="true"
        :status="formError ? 'error' : undefined"
        placeholder="如：官网改版"
        :maxlength="200"
        @update:model-value="formError = ''"
      />
      <p v-if="formError" class="yz-field__error" role="alert">{{ formError }}</p>
    </div>

    <div class="yz-field-row">
      <label class="yz-field-label" for="new-project-desc">项目说明</label>
      <YzInput
        id="new-project-desc"
        v-model="form.description"
        type="textarea"
        :autosize="{ minRows: 2, maxRows: 6 }"
        placeholder="一句话说明项目目标"
      />
    </div>

    <div class="yz-field-row">
      <span class="yz-field-label">负责人</span>
      <YzSelect
        aria-label="指定负责人"
        v-model="form.pm_id"
        :options="pmOptions"
        :placeholder="`不选默认你自己（${meName || '当前账号'}）`"
        filterable
        clearable
      />
      <p class="yz-field-hint">不选就默认是你自己。项目状态在项目概览、空间页或看板概览里修改。</p>
    </div>

    <div class="yz-field-row">
      <span class="yz-field-label">所属空间</span>
      <YzSelect
        aria-label="所属空间"
        v-model="form.space_id"
        :options="spaceOptions"
        placeholder="选择所属空间（不选则不归空间）"
        clearable
        filterable
      />
    </div>

    <template #footer>
      <YzButton :disabled="submitting" @click="requestClose">取消</YzButton>
      <YzButton variant="primary" :loading="submitting" :disabled="submitting" @click="submit">
        建好项目
      </YzButton>
    </template>
  </YzModal>
</template>
