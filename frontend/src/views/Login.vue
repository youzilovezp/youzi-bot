<template>
  <div class="login-page">
    <n-card title="研发过程管理" class="login-card">
      <div class="note">
        用飞书账号登录。登录是白名单制：未在系统里录入过的成员会被拒绝。
      </div>

      <n-space vertical :size="12">
        <div v-if="isMock">
          <label class="field-label" for="login-open-id">
            mock 模式：以谁的身份登录（须已在 users 表里）
          </label>
          <n-input
            :input-props="{ id: 'login-open-id' }"
            v-model:value="mockOpenId"
            placeholder="feishu_open_id，例如 ou_me_pm"
          />
        </div>

        <n-button
          type="primary"
          size="large"
          :loading="loggingIn"
          :disabled="loggingIn"
          @click="startFeishuLogin"
        >
          用飞书登录
        </n-button>

        <div class="note" v-if="!me">
          未登录。登录后会回到你刚才打开的页面。
        </div>
        <div class="note" v-else>
          已登录：{{ me.name }}（{{ me.role }}）· 来源 {{ me.via }}
        </div>
      </n-space>
    </n-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { resolveAuth, setUser } from '../auth.js'
import { notify } from '../feedback.js'

const route = useRoute()
const router = useRouter()
const loggingIn = ref(false)
const mockOpenId = ref('')
const isMock = ref(true)
const me = ref(null)

/** 已登录的人不该停在登录页：直接送回原来要去的页面 */
function targetPath() {
  const r = route.query.redirect
  const saved = sessionStorage.getItem(TARGET_KEY)
  sessionStorage.removeItem(TARGET_KEY)
  if (typeof r === 'string' && r.startsWith('/')) return r
  if (saved && saved.startsWith('/')) return saved
  return '/projects'
}

const TARGET_KEY = 'pmtool_login_redirect'

onMounted(async () => {
  // 登录回调 302 回来可能带 ?login=ok（LOGIN_SUCCESS_REDIRECT 指向设置页时走那边）
  const params = new URLSearchParams(window.location.search)
  if (params.get('login')) {
    window.history.replaceState({}, '', '/login')
  }
  const [user, mode] = await Promise.all([
    resolveAuth(true),
    api.authMode().catch(() => ({ mock: true })),
  ])
  me.value = user
  isMock.value = Boolean(mode?.mock)
  if (user) {
    setUser(user)
    notify.success(`已登录：${user.name}`)
    router.replace(targetPath())
  }
})

async function startFeishuLogin() {
  if (loggingIn.value) return
  loggingIn.value = true
  try {
    const q = mockOpenId.value
      ? `?as_user=${encodeURIComponent(mockOpenId.value)}`
      : ''
    // 整页跳去飞书后路由 query 就丢了，先记在 sessionStorage 里
    sessionStorage.setItem(TARGET_KEY, targetPath())
    const { authorize_url } = await api.loginUrl(q)
    window.location.href = authorize_url
  } catch (e) {
    loggingIn.value = false
    notify.error(e)
  }
}
</script>

<style scoped>
.login-page {
  display: flex;
  justify-content: center;
  padding-top: 8vh;
}
.login-card {
  width: 100%;
  max-width: 420px;
}
</style>
