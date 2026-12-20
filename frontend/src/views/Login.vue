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

      <!-- 页面标题：除了给读屏一个页面名，也给 <main aria-labelledby> 一个落点。
           之前登录页整个没有 h1/h2，读屏只能报「表单」。 -->
      <h1 id="page-title" class="login-title">登录</h1>

      <!-- 主路径：飞书登录。默认就是它，账号密码折叠在下面备用。 -->
      <n-space vertical :size="12">
        <n-button
          type="primary"
          size="large"
          class="login-btn-feishu"
          :loading="feishuLoading"
          :disabled="feishuLoading || !feishuReady"
          @click="startFeishu"
        >
          用飞书登录
        </n-button>

        <div v-if="feishuProblem" class="login-error" role="alert">
          {{ feishuProblem }}
        </div>
        <div v-else class="note">
          用你的飞书账号登录。账号需由管理员预先开通。
        </div>

        <div class="login-alt">
          <button
            type="button"
            class="login-alt-toggle"
            :aria-expanded="showPassword ? 'true' : 'false'"
            aria-controls="login-password-form"
            @click="showPassword = !showPassword"
          >
            {{ showPassword ? '收起账号密码登录' : '改用账号密码登录' }}
          </button>
        </div>

        <!-- 备用路径：账号密码。默认收起 —— 飞书是默认登录方式。 -->
        <form
          v-show="showPassword"
          id="login-password-form"
          class="login-form"
          @submit.prevent="submit"
        >
          <n-space vertical :size="12">
            <div>
              <label class="field-label" for="login-username">账号</label>
              <n-input
                :input-props="{
                  id: 'login-username',
                  name: 'username',
                  autocomplete: 'username',
                  autocapitalize: 'none',
                  autocorrect: 'off',
                  spellcheck: 'false',
                  enterkeyhint: 'next',
                }"
                v-model:value="username"
                placeholder="账号，例如 admin"
              />
            </div>

            <div>
              <label class="field-label" for="login-password">密码</label>
              <n-input
                type="password"
                show-password-on="click"
                :input-props="{
                  id: 'login-password',
                  name: 'password',
                  autocomplete: 'current-password',
                  enterkeyhint: 'go',
                }"
                v-model:value="password"
                placeholder="密码"
              />
            </div>

            <div v-if="error" class="login-error" role="alert">{{ error }}</div>

            <n-button
              type="primary"
              size="large"
              id="login-password-submit"
              class="login-submit"
              attr-type="submit"
              :loading="loggingIn"
              :disabled="loggingIn"
            >
              登录
            </n-button>

            <div class="note">
              默认账号 admin / admin。登录后进入你刚才打开的页面。
            </div>
          </n-space>
        </form>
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
const feishuLoading = ref(false)
const showPassword = ref(false)
/** 飞书 OAuth 能不能用：问后端 /api/auth/mode（凭据没配就不能假装能用）。 */
const feishuReady = ref(true)
/**
 * 后端答不上来 / 明确说没配凭据时，给出**能照着做**的提示。
 *
 * 为什么分两种：老版本后端（没 feishu_ready 字段）会答成 undefined，
 * 那是「后端版本对不上」，不是「凭据没配」—— 提示成后者会让人白找管理员。
 */
const feishuProblem = ref('')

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

/** 发起飞书 OAuth：整页跳到 authorize_url（浏览器流程）。 */
async function startFeishu() {
  if (feishuLoading.value) return
  feishuLoading.value = true
  error.value = ''
  try {
    // 记下原地址：授权回来后要回这里，而不是默认首页
    const target = targetPath()
    if (target !== '/projects') sessionStorage.setItem(TARGET_KEY, target)
    const { authorize_url } = await api.loginUrl()
    window.location.href = authorize_url
  } catch (e) {
    error.value = e?.message || '发起飞书登录失败'
    feishuLoading.value = false
  }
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
    return
  }
  // 问后端飞书登录是否就绪（凭据没配就走不了）
  try {
    const mode = await api.authMode()
    if (mode && 'feishu_ready' in mode) {
      feishuReady.value = Boolean(mode.feishu_ready)
      if (!feishuReady.value) {
        feishuProblem.value =
          '飞书登录未就绪：服务端没配飞书应用凭据（FEISHU_APP_ID / FEISHU_APP_SECRET）。' +
          '请联系管理员，或用下方账号密码登录。'
      }
    } else {
      // 老版本后端：没有 feishu_ready 字段 —— 是版本对不上，不是凭据没配
      feishuReady.value = false
      feishuProblem.value =
        '飞书登录不可用：服务端版本与前端不匹配（/api/auth/mode 没有 feishu_ready 字段）。' +
        '请重启后端到与前端同一版本，或用下方账号密码登录。'
    }
  } catch {
    feishuReady.value = false
    feishuProblem.value =
      '飞书登录不可用：连不上服务端（/api/auth/mode 请求失败）。' +
      '请检查后端是否在运行，或用下方账号密码登录。'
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
  gap: var(--pm-gap-10);
  margin-bottom: var(--pm-gap-14);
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
  color: var(--pm-ink-ghost);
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
  margin-bottom: var(--pm-gap-8);
}
.login-submit {
  width: 100%;
}
/* 备用路径的展开开关：像一个链接，不像一个主按钮。 */
.login-alt {
  border-top: 1px solid var(--pm-line);
  padding-top: var(--pm-gap-8);
}
.login-alt-toggle {
  background: none;
  border: 0;
  padding: 0;
  font: inherit;
  font-size: 0.8125rem;
  color: var(--pm-accent);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.login-alt-toggle:hover {
  color: var(--pm-accent-hover);
}
/* 键盘焦点必须看得见（去掉 outline 会让键盘用户找不到焦点）。 */
.login-alt-toggle:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 2px;
}
.login-form {
  padding-top: var(--pm-gap-8);
}
</style>
