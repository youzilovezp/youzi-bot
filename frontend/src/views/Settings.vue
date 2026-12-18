<template>
  <div>
    <h2>设置</h2>
    <div class="note">
      用户、通知订阅、飞书接入。默认用账号密码登录（登录页），飞书 OAuth 作为备选。
    </div>

    <n-space vertical style="max-width: 520px">
      <n-card title="登录状态">
        <div class="note">
          登录成功后后端会种 <code>pmtool_session</code> Cookie 并跳回本页。
        </div>
        <n-space style="margin-top: 8px">
          <n-button
            type="primary"
            :loading="loggingIn"
            :disabled="loggingIn"
            @click="startFeishuLogin"
          >
            用飞书登录
          </n-button>
          <n-button v-if="me" :loading="loggingOut" :disabled="loggingOut" @click="logout">
            登出
          </n-button>
          <n-button :loading="refreshing" @click="refreshMe">刷新登录态</n-button>
        </n-space>
        <div v-if="me" class="note" style="margin-top: 8px">
          已登录：{{ me.name }}（{{ me.role }}）· 来源 {{ me.via }}
        </div>
        <div v-else class="note" style="margin-top: 8px">未登录</div>

        <div v-if="isMock" style="margin-top: 8px">
          <label class="field-label" for="mock-open-id">
            mock 模式：以谁的身份登录（须已在 users 表里）
          </label>
          <n-input
            :input-props="{ id: 'mock-open-id' }"
            v-model:value="mockOpenId"
            placeholder="feishu_open_id，例如 ou_me_pm"
          />
          <div class="note" style="margin-top: 4px">
            仅本地开发用：直接指定身份，跳过密码。正式使用请走登录页的账号密码。
          </div>
        </div>
      </n-card>

      <n-card title="纠错">
        <div class="note">
          改业绩口径（责任归属、严重度、修复/验证时间、打回时间）。
          原值不覆盖，另写新记录并留审计。理由必填，仅 lead 可用。
        </div>
        <n-button type="primary" style="margin-top: 8px" @click="goCorrections">
          打开纠错页
        </n-button>
      </n-card>

      <n-card title="通知订阅">
        <div class="note">
          按「人 × 事件类型」订阅你要收到的通知，并查看通知的发送记录与失败原因。
        </div>
        <n-button type="primary" style="margin-top: 8px" @click="goNotifications">
          打开通知设置
        </n-button>
      </n-card>

      <n-card title="人员管理">
        <div class="note">
          建号、改角色、停用启用、重置密码。人员列表在独立页面，
          只有 lead 能操作（角色是权限的根）。
        </div>
        <n-button type="primary" style="margin-top: 8px" @click="goUsers">
          打开人员列表
        </n-button>
      </n-card>

      <n-card title="本地验证身份">
        <div class="note">无飞书凭据时用 X-User-Id 头切身份（仅本地验证）。</div>
        <n-space vertical>
          <div>
            <label class="field-label" for="local-user-id">当前用户 ID</label>
            <n-input :input-props="{ id: 'local-user-id' }" v-model:value="userId" placeholder="用户 ID" />
          </div>
          <n-button :loading="savingId" :disabled="savingId" @click="saveUserId">保存</n-button>
        </n-space>
      </n-card>
    </n-space>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api/index.js'
import { clearUser, setUser } from '../auth.js'
import { notify } from '../feedback.js'

const router = useRouter()
const userId = ref(localStorage.getItem('pmtool_user_id') || '')
const me = ref(null)
const mockOpenId = ref('')
const isMock = ref(true)
const loggingIn = ref(false)
const loggingOut = ref(false)
const refreshing = ref(false)
const savingId = ref(false)

function goUsers() {
  router.push('/users')
}

function goNotifications() {
  router.push('/notifications')
}

function goCorrections() {
  router.push('/corrections')
}

async function saveUserId() {
  if (savingId.value) return
  savingId.value = true
  localStorage.setItem('pmtool_user_id', userId.value.trim())
  try {
    await refreshMe()
    notify.success(userId.value.trim() ? '已切换身份' : '已清空身份')
  } finally {
    savingId.value = false
  }
}

/** 发起飞书 OAuth：整页跳到 authorize_url（浏览器流程） */
async function startFeishuLogin() {
  if (loggingIn.value) return
  loggingIn.value = true
  try {
    const q = mockOpenId.value ? `?as_user=${encodeURIComponent(mockOpenId.value)}` : ''
    const { authorize_url } = await api.loginUrl(q)
    window.location.href = authorize_url
  } catch (e) {
    notify.error(e)
    loggingIn.value = false
  }
}

async function logout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    await api.logout()
  } catch {
    /* 登出接口失败也把本地态清掉，不然用户会卡在「已登录」 */
  } finally {
    me.value = null
    // 本地验证身份（X-User-Id）也要一起清：否则 /api/auth/me 仍会认出当前用户，
    // 登出后又被登录页送回业务页（实测把登出变成了假登出）。
    localStorage.removeItem('pmtool_user_id')
    localStorage.removeItem('pmtool_session')
    userId.value = ''
    clearUser()
    loggingOut.value = false
  }
  notify.success('已登出')
  // 登出后送登录页：留在设置页只会看到一片 401
  router.replace('/login')
}

async function refreshMe() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    me.value = await api.me()
    setUser(me.value)
  } catch {
    me.value = null
    clearUser()
  } finally {
    refreshing.value = false
  }
}

onMounted(async () => {
  // 登录回调 302 回来后带着 ?login=ok，清掉 query 并刷新登录态
  const params = new URLSearchParams(window.location.search)
  const fromLogin = params.get('login')
  if (fromLogin) {
    window.history.replaceState({}, '', '/settings')
  }
  await refreshMe()
  if (me.value) {
    notify.success(`已登录：${me.value.name}`)
    // 从登录页过来的（跳去飞书前记了原地址）：登完回原页
    if (fromLogin) {
      const saved = sessionStorage.getItem('pmtool_login_redirect')
      sessionStorage.removeItem('pmtool_login_redirect')
      if (saved && saved.startsWith('/') && saved !== '/login') {
        router.replace(saved)
        return
      }
    }
  }
})
</script>
