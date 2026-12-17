<template>
  <div>
    <h2>设置</h2>
    <div class="note">
      用户、通知订阅、飞书接入。
      当前登录用 X-User-Id 头（本地验证）；飞书 OAuth 登录见后端 /api/auth/feishu/login。
    </div>
    <n-space vertical style="max-width: 420px">
      <n-input v-model:value="userId" placeholder="当前用户 ID（本地验证用）" />
      <n-button type="primary" @click="save">保存</n-button>
    </n-space>
  </div>
</template>
<script setup>
import { ref } from 'vue'
const userId = ref(localStorage.getItem('pmtool_user_id') || '')
function save() {
  localStorage.setItem('pmtool_user_id', userId.value)
  alert('已保存')
}
</script>
