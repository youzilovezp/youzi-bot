<template>
  <div class="login-page">
    <n-card class="login-card">
      <div class="login-brand">
        <img src="/favicon.svg" alt="" width="34" height="34" />
        <div>
          <div class="login-brand-name">you.zi</div>
          <div class="login-brand-sub">研发过程管理</div>
        </div>
      </div>
      <div class="note">
        用账号密码登录。账号由管理员开通，初始密码见交付说明。
      </div>

      <!-- 页面标题：除了给读屏一个页面名，也给 <main aria-labelledby> 一个落点。
           之前登录页整个没有 h1/h2，读屏只能报「表单」。 -->
      <h1 id="page-title" class="login-title">登录</h1>

      <n-space vertical :size="12">
        <div>
          <label class="field-label" for="login-username">账号</label>
          <n-input
            :input-props="{ id: 'login-username' }"
            v-model:value="username"
            placeholder="账号，例如 admin"
            @keyup.enter="submit"
          />
        </div>

        <div>
          <label class="field-label" for="login-password">密码</label>
          <n-input
            type="password"
            show-password-on="click"
            :input-props="{ id: 'login-password' }"
            v-model:value="password"
            placeholder="密码"
            @keyup.enter="submit"
          />
        </div>

        <div v-if="error" class="login-error" role="alert">{{ error }}</div>

        <n-button
          type="primary"
          size="large"
          class="login-submit"
          :loading="loggingIn"
          :disabled="loggingIn"
          @click="submit"
        >
          登录
        </n-button>

        <div class="note">
          默认账号 admin / admin。登录后进入你刚才打开的页面。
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
const username = ref('')
const password = ref('')
const error = ref('')
const loggingIn = ref(false)

const TARGET_KEY = 'pmtool_login_redirect'

/** 已登录的人不该停在登录页：直接送回原来要去的页面 */
function targetPath() {
  const r = route.query.redirect
  const saved = sessionStorage.getItem(TARGET_KEY)
  sessionStorage.removeItem(TARGET_KEY)
  if (typeof r === 'string' && r.startsWith('/')) return r
  if (saved && saved.startsWith('/')) return saved
  return '/projects'
}

onMounted(async () => {
  // 飞书 OAuth 回调回来可能带 ?login=ok（走的是另一条登录路径）
  const params = new URLSearchParams(window.location.search)
  if (params.get('login')) {
    window.history.replaceState({}, '', '/login')
  }
  const user = await resolveAuth(true)
  if (user) {
    setUser(user)
    notify.success(`已登录：${user.name}`)
    router.replace(targetPath())
  }
})

async function submit() {
  if (loggingIn.value) return
  error.value = ''
  if (!username.value.trim()) {
    error.value = '请输入账号'
    return
  }
  if (!password.value) {
    error.value = '请输入密码'
    return
  }
  loggingIn.value = true
  try {
    await api.login(username.value.trim(), password.value)
    // 凭证由服务端种成 httponly Cookie；本地不存 token
    // （存进 localStorage 就等于绕过了 httponly 的保护，XSS 时可被读走）
    const user = await resolveAuth(true)
    setUser(user)
    notify.success(`已登录：${user?.name || username.value}`)
    router.replace(targetPath())
  } catch (e) {
    error.value = e?.message || '登录失败'
    password.value = ''
  } finally {
    loggingIn.value = false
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
.login-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}
.login-brand img {
  border-radius: 8px;
  flex: none;
}
.login-brand-name {
  font-size: 1.25rem;
  font-weight: 600;
  line-height: 1.1;
}
.login-brand-sub {
  font-size: 0.75rem;
  color: var(--pm-text-muted);
}
.login-error {
  color: var(--pm-danger);
  font-size: 0.8125rem;
}
/* 登录页标题：视觉上不抢（品牌名已经是最大的字），
   但要有正确的语义层级与可读的对比度。 */
.login-title {
  font-size: var(--pm-text-page);
  font-weight: 600;
  color: var(--pm-ink);
  margin-bottom: var(--pm-gap-sm);
}
</style>
