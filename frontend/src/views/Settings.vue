<template>
  <div>
    <h2>设置</h2>
    <div class="note">
      用户、通知订阅、飞书接入。登录走飞书 OAuth（后端已实现，本地 mock 可验证）。
    </div>

    <n-space vertical style="max-width: 520px">
      <n-card title="飞书登录">
        <div class="note">
          登录成功后会签发本系统会话 token（存 localStorage）。<br />
          没接真实飞书时可用下面的「本地验证身份」。
        </div>
        <n-space style="margin-top: 8px">
          <n-button type="primary" @click="startFeishuLogin">用飞书登录</n-button>
          <n-button v-if="sessionToken" @click="logout">登出</n-button>
        </n-space>
        <div v-if="sessionToken" class="note" style="margin-top: 8px">
          已登录：会话 token 已保存（{{ sessionToken.slice(0, 12) }}…）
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
import { ref } from 'vue'
import api from '../api/index.js'

const userId = ref(localStorage.getItem('pmtool_user_id') || '')
const sessionToken = ref(localStorage.getItem('pmtool_session') || '')

function saveUserId() {
  localStorage.setItem('pmtool_user_id', userId.value)
  // 一旦用本地身份，就清掉会话，避免两者冲突
  localStorage.removeItem('pmtool_session')
  sessionToken.value = ''
  alert('已保存')
}

/** 发起飞书 OAuth：拿到 authorize_url 后跳转（mock 模式下会直接带 code 回来） */
async function startFeishuLogin() {
  try {
    const { authorize_url } = await api.loginUrl()
    window.location.href = authorize_url
  } catch (e) {
    alert(`发起登录失败：${e.message || e}`)
  }
}

async function logout() {
  try {
    await api.logout()
  } catch {
    /* 忽略：本地清掉即可 */
  }
  localStorage.removeItem('pmtool_session')
  sessionToken.value = ''
  alert('已登出')
}

/**
 * 回调页处理：飞书授权后会带 code + state 回跳。
 * 后端回调接口会种 Cookie 并返回 token；这里把 token 记到 localStorage。
 */
async function handleCallback() {
  const params = new URLSearchParams(window.location.search)
  const code = params.get('code')
  const state = params.get('state')
  if (!code || !state) return
  try {
    const res = await fetch(`/api/auth/feishu/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`, {
      credentials: 'include',
    })
    const body = await res.json()
    if (res.ok && body.token) {
      localStorage.setItem('pmtool_session', body.token)
      sessionToken.value = body.token
      window.history.replaceState({}, '', '/settings')
      alert(`登录成功：${body.name}（${body.role}）`)
    } else {
      alert(`登录失败：${body.detail || res.status}`)
    }
  } catch (e) {
    alert(`登录失败：${e.message || e}`)
  }
}

handleCallback()
</script>
