<template>
  <div class="login-page">
    <div class="login-shell">
      <aside class="login-aside">
        <div class="login-aside-brand">
          <img
            src="/favicon.svg"
            alt=""
            width="40"
            height="40"
            class="login-aside-mark"
          />
          <div>
            <div class="login-aside-name">you.zi</div>
            <div class="login-aside-sub">研发过程管理</div>
          </div>
        </div>
        <p class="login-aside-lead">把小团队的研发过程记清楚。</p>
        <ul class="login-aside-list">
          <li>项目、验收、快速跟进问题，一条链路看全</li>
          <li>只看事实，不给人打分排名</li>
          <li>登记错了能改，改了什么查得到</li>
        </ul>
        <div class="login-aside-foot">you.zi · 研发过程管理</div>
      </aside>

      <section class="login-main">
        <!-- 页面标题：除了给读屏一个页面名，也给 <main aria-labelledby> 一个落点。
             之前登录页整个没有 h1/h2，读屏只能报「表单」。 -->
        <h1 id="page-title" class="login-title">登录</h1>
        <p class="login-hint">{{ feishuReady ? '用飞书账号登录。' : '用账号密码登录。' }}</p>

        <!-- 主路径：飞书登录。默认就是它，账号密码折叠在下面备用。 -->
        <n-space vertical :size="12">
          <!-- 登录失败原因（后端送回 ?login_error=）。放在这里而不是密码表单里：
               飞书登录失败时密码表单是收起的，错误藏在折叠区里等于没显示。 -->
          <div v-if="error" class="login-error" role="alert">{{ error }}</div>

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

          <div v-if="feishuProblem" class="notice-banner login-notice" role="status">
            {{ feishuProblem }}
          </div>
          <div v-else class="note">
            用你的飞书账号登录。需要管理员先开通账号。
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
            <div class="login-fields">
              <div class="field-row">
                <label class="field-label field-label--required" for="login-username">账号</label>
                <n-input
                  :input-props="{
                    id: 'login-username',
                    name: 'username',
                    autocomplete: 'username',
                    autocapitalize: 'none',
                    autocorrect: 'off',
                    spellcheck: 'false',
                    enterkeyhint: 'next',
                    'aria-required': 'true',
                    'aria-invalid': fieldError === 'username' ? 'true' : undefined,
                  }"
                  :status="fieldError === 'username' ? 'error' : undefined"
                  v-model:value="username"
                  placeholder="输入你的登录账号"
                  @update:value="fieldError = ''"
                />
              </div>

              <div class="field-row">
                <label class="field-label field-label--required" for="login-password">密码</label>
                <n-input
                  type="password"
                  show-password-on="click"
                  :input-props="{
                    id: 'login-password',
                    name: 'password',
                    autocomplete: 'current-password',
                    enterkeyhint: 'go',
                    'aria-required': 'true',
                    'aria-invalid': fieldError === 'password' ? 'true' : undefined,
                  }"
                  :status="fieldError === 'password' ? 'error' : undefined"
                  v-model:value="password"
                  placeholder="输入密码"
                  @update:value="fieldError = ''"
                />
              </div>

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

              <div class="note login-back-note">登录后回到你刚才打开的页面。</div>
            </div>
          </form>
        </n-space>
      </section>
    </div>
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
/** 哪个字段空着：'username' | 'password' | '' */
const fieldError = ref('')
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
  return '/board'
}

/** 发起飞书 OAuth：整页跳到 authorize_url（浏览器流程）。 */
async function startFeishu() {
  if (feishuLoading.value) return
  feishuLoading.value = true
  error.value = ''
  try {
    // 记下原地址：授权回来后要回这里，而不是默认首页
    const target = targetPath()
    if (target !== '/board') sessionStorage.setItem(TARGET_KEY, target)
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
  // 登录失败被后端送回来时带 ?login_error=<原因>：显示出来，别让用户对着一屏白。
  const loginError = params.get('login_error')
  if (loginError) {
    error.value = loginError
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
    fieldError.value = 'username'
    return
  }
  if (!password.value) {
    fieldError.value = 'password'
    return
  }
  loggingIn.value = true
  try {
    await api.login(username.value.trim(), password.value)
    // 凭证由服务端种成 httponly Cookie；本地不存 token
    // （存进 localStorage 就等于绕过了 httponly 的保护，XSS 时可被读走）
    // 旧版本可能在 localStorage 里留有同名 token，顺手清掉。
    localStorage.removeItem('pmtool_session')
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
  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--pm-gap-32) var(--pm-gap-24);
  box-sizing: border-box;
  background:
    radial-gradient(520px 320px at 12% 8%, var(--pm-accent-subtle), transparent 70%),
    radial-gradient(480px 300px at 88% 92%, var(--pm-line-soft), transparent 70%),
    var(--pm-canvas);
}
/* 左右分栏：左边品牌与产品主张（强调色实底），右边登录操作 */
.login-shell {
  display: grid;
  grid-template-columns: minmax(0, 380px) minmax(0, 440px);
  width: 100%;
  max-width: 820px;
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-xl);
  box-shadow: var(--pm-shadow-popover);
  overflow: hidden;
}
.login-aside {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-16);
  padding: var(--pm-gap-32) var(--pm-gap-28);
  /* 深色下强调色更亮（#4aa8d8），直接拿来做渐变会变成一块刺眼的亮蓝。
     用 --pm-login-aside-bg 一个 token 承载：亮色是强调色渐变，
     深色是深蓝渐变（见 styles/global.css 的 .dark 段）。 */
  background: var(--pm-login-aside-bg);
  color: var(--pm-login-aside-fg);
  overflow: hidden;
}
.login-aside::after {
  content: '';
  position: absolute;
  right: -90px;
  bottom: -120px;
  width: 300px;
  height: 300px;
  border-radius: 50%;
  background: radial-gradient(circle, var(--pm-accent-soft), transparent 68%);
  opacity: 0.28;
  pointer-events: none;
}
.login-aside > * {
  position: relative;
  z-index: 1;
}
.login-aside-brand {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
}
.login-aside-mark {
  flex: none;
  padding: 4px;
  background: var(--pm-ground);
  border-radius: var(--pm-radius-lg);
  box-sizing: border-box;
}
.login-aside-name {
  font-size: var(--pm-text-brand);
  font-weight: 600;
  line-height: 1.1;
  letter-spacing: -0.01em;
}
.login-aside-sub {
  font-size: var(--pm-text-caption);
  opacity: 0.85;
}
.login-aside-lead {
  margin: var(--pm-gap-10) 0 0;
  font-size: var(--pm-text-title);
  font-weight: 500;
  line-height: 1.65;
}
.login-aside-list {
  margin: 0;
  padding-left: 1.1em;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-10);
  font-size: var(--pm-text-caption);
  line-height: 1.65;
  opacity: 0.92;
}
.login-aside-list li::marker {
  color: var(--pm-accent-soft);
}
.login-aside-foot {
  margin-top: auto;
  font-size: var(--pm-text-micro);
  letter-spacing: 0.08em;
  opacity: 0.65;
  text-transform: uppercase;
}
.login-main {
  display: flex;
  flex-direction: column;
  padding: var(--pm-gap-32) var(--pm-gap-28);
}
/* 登录页标题：有正确的语义层级与可读的对比度 */
.login-title {
  font-size: var(--pm-text-brand);
  font-weight: 600;
  color: var(--pm-ink);
  margin-bottom: var(--pm-gap-6);
  letter-spacing: -0.02em;
}
.login-hint {
  margin: 0 0 var(--pm-gap-20);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.login-error {
  color: var(--pm-danger);
  font-size: var(--pm-text-caption);
}
.login-btn-feishu,
.login-submit {
  width: 100%;
}
.login-fields {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-14);
}
.login-fields .field-row {
  margin: 0;
}
.login-back-note {
  margin: 0;
}
.login-notice {
  margin: 0;
  font-size: var(--pm-text-caption);
  line-height: 1.55;
}
/* 备用路径的展开开关：像一个链接，不像一个主按钮。 */
.login-alt {
  border-top: 1px solid var(--pm-line);
  padding-top: var(--pm-gap-8);
}
.login-alt-toggle {
  display: inline-flex;
  align-items: center;
  min-height: 1.75rem;
  background: none;
  border: 0;
  padding: 0 var(--pm-gap-4);
  margin-left: calc(-1 * var(--pm-gap-4));
  font: inherit;
  font-size: var(--pm-text-caption);
  color: var(--pm-accent);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
  border-radius: var(--pm-radius);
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
@media (max-width: 760px) {
  .login-page {
    align-items: flex-start;
    padding: var(--pm-gap-16);
  }
  .login-shell {
    grid-template-columns: 1fr;
    max-width: 440px;
  }
  .login-aside {
    display: none;
  }
}
</style>
