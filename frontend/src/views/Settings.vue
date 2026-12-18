<template>
  <div>
    <h2>设置</h2>
    <div class="note">
      用户、通知订阅、飞书接入。登录走飞书 OAuth（后端已实现，本地 mock 可验证）。
    </div>

    <n-space vertical style="max-width: 520px">
      <n-card title="飞书登录">
        <div class="note">
          登录成功后后端会种 <code>pmtool_session</code> Cookie 并跳回本页。
        </div>
        <n-space style="margin-top: 8px">
          <n-button type="primary" @click="startFeishuLogin">用飞书登录</n-button>
          <n-button v-if="me" @click="logout">登出</n-button>
          <n-button @click="refreshMe">刷新登录态</n-button>
        </n-space>
        <div v-if="me" class="note" style="margin-top: 8px">
          已登录：{{ me.name }}（{{ me.role }}）· 来源 {{ me.via }}
        </div>
        <div v-else class="note" style="margin-top: 8px">未登录</div>

        <div v-if="isMock" class="note" style="margin-top: 8px">
          mock 模式：可填「以谁的身份登录」的 open_id（须已在 users 表里）。
          <n-input
            v-model:value="mockOpenId"
            placeholder="feishu_open_id，例如 ou_me_pm"
            style="margin-top: 6px"
          />
        </div>
      </n-card>

      <n-card title="本地验证身份">
        <div class="note">无飞书凭据时用 X-User-Id 头切身份（仅本地验证）。</div>
        <n-space vertical>
          <n-input v-model:value="userId" placeholder="当前用户 ID" />
          <n-button @click="saveUserId">保存</n-button>
        </n-space>
      </n-card>
    </n-space>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api/index.js'

const userId = ref(localStorage.getItem('pmtool_user_id') || '')
const me = ref(null)
const mockOpenId = ref('')
const isMock = ref(true)

function saveUserId() {
  localStorage.setItem('pmtool_user_id', userId.value)
  refreshMe()
}

/** 发起飞书 OAuth：整页跳到 authorize_url（浏览器流程） */
async function startFeishuLogin() {
  try {
    const q = mockOpenId.value ? `?as_user=${encodeURIComponent(mockOpenId.value)}` : ''
    const { authorize_url } = await api.loginUrl(q)
    window.location.href = authorize_url
  } catch (e) {
    alert(`发起登录失败：${e.message || e}`)
  }
}

async function logout() {
  try {
    await api.logout()
  } catch {
    /* 忽略 */
  }
  me.value = null
  alert('已登出')
}

async function refreshMe() {
  try {
    me.value = await api.me()
  } catch {
    me.value = null
  }
}

onMounted(async () => {
  // 登录回调 302 回来后带着 ?login=ok，清掉 query 并刷新登录态
  const params = new URLSearchParams(window.location.search)
  if (params.get('login')) {
    window.history.replaceState({}, '', '/settings')
  }
  await refreshMe()
})
</script>
