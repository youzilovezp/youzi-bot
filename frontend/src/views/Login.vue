<script setup>
/**
 * 登录页。
 *
 * 主路径是飞书 OAuth（整页跳走），账号密码是折叠的备用路径。
 * 背景特效在 LoginBackdrop.vue（交互网格 + 两条流动光带，纯 CSS/SVG）。
 */
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChevronDown, ChevronUp, LucideArrowRight } from '@lucide/vue'
import api from '../api/index.js'
import { resolveAuth, setUser } from '../auth.js'
import { notify } from '../feedback.js'
import { resolveLoginTarget, TARGET_KEY } from '../loginTarget.js'
import { enterList } from '../motion.js'
import LoginAside from '../components/login/LoginAside.vue'
import LoginBackdrop from '../components/login/LoginBackdrop.vue'
import FeishuMark from '../components/FeishuMark.vue'
import YzButton from '../components/ui/YzButton.vue'
import YzInput from '../components/ui/YzInput.vue'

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

/**
 * 登录失败的原因放在 URL 上（?login_error=…），这样刷新、复制链接、后退
 * 都还带着它 —— 用户不用把「密码错了」再猜一遍。
 *
 * 之前读完参数就 replaceState 抹掉，刷新一下错误提示就没了；
 * 表单登录的失败更是只在内存里，刷新必定丢。
 *
 * 两个来源统一走这里：
 * - 飞书 OAuth 失败：后端 302 送回 /login?login_error=…
 * - 账号密码失败：前端自己写上去
 */
function readLoginError() {
  const raw = new URLSearchParams(window.location.search).get('login_error')
  return raw ? raw.trim() : ''
}

/** 把错误原因写进 URL（不重新加载页面）。 */
function writeLoginError(message) {
  const url = new URL(window.location.href)
  url.searchParams.set('login_error', message)
  window.history.replaceState({}, '', url)
}

/** 清掉 URL 里的错误原因 —— 用户已经开始重试了，别再挂着上一条。 */
function clearLoginError() {
  const url = new URL(window.location.href)
  if (!url.searchParams.has('login_error')) return
  url.searchParams.delete('login_error')
  window.history.replaceState({}, '', url)
}

/** 已登录的人不该停在登录页：直接送回原来要去的页面 */
function targetPath() {
  const saved = sessionStorage.getItem(TARGET_KEY)
  sessionStorage.removeItem(TARGET_KEY)
  return resolveLoginTarget({ redirect: route.query.redirect, saved })
}

/** 发起飞书 OAuth：整页跳到 authorize_url（浏览器流程）。 */
async function startFeishu() {
  if (feishuLoading.value) return
  feishuLoading.value = true
  error.value = ''
  clearLoginError()
  try {
    // 记下原地址：授权回来后要回这里，而不是默认首页
    const target = targetPath()
    if (target !== '/board') sessionStorage.setItem(TARGET_KEY, target)
    const { authorize_url } = await api.loginUrl()
    window.location.href = authorize_url
  } catch (e) {
    error.value = e?.message || '发起飞书登录失败'
    // 也写进 URL：这一跳是整页跳走，刷新回来还能看到为什么没跳成。
    writeLoginError(error.value)
    feishuLoading.value = false
  }
}

onMounted(async () => {
  // 飞书 OAuth 回调回来可能带 ?login=ok（走的是另一条登录路径）
  // 只删 login 这一个参数 —— 早前这里 replaceState 成 '/login'，
  // 会把 login_error、redirect 一起抹掉。
  const params = new URLSearchParams(window.location.search)
  if (params.get('login')) {
    const url = new URL(window.location.href)
    url.searchParams.delete('login')
    window.history.replaceState({}, '', url)
  }
  // 登录失败被后端送回来时带 ?login_error=<原因>：显示出来，别让用户对着一屏白。
  // 参数**留在 URL 上** —— 刷新、复制链接、后退都还带着它，用户不用把
  // 「密码错了」再猜一遍。以前这里读完就 replaceState 抹掉，刷新一下就没了。
  const loginError = readLoginError()
  if (loginError) {
    error.value = loginError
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

  // 入场编排：品牌栏与表单依次浮现（reduced-motion 下 enterList 直接落终态）。
  // 只在还没被弹走时播 —— 上面 resolveAuth 命中就 return 了，页面已不在。
  enterList(document.querySelectorAll('.login-aside > *, .login-main > *'), {
    delay: 0.05,
    stagger: 0.045,
    // 登录表单里有按钮和输入框：入场时位移会让它们在动画期间点空，
    // 所以这一页只淡入、不位移（品牌栏也跟着不位移，保持两侧一致）。
    rise: 0,
  })
})

async function submit() {
  if (loggingIn.value) return
  error.value = ''
  // 用户开始重试了：URL 上那条旧原因也一起清掉，别让新一次尝试挂着上一条。
  clearLoginError()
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
    // 写进 URL：刷新、复制链接、后退都还带着失败原因（以前只在内存里，刷新即丢）。
    writeLoginError(error.value)
    password.value = ''
  } finally {
    loggingIn.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <LoginBackdrop />

    <div class="login-shell">
      <LoginAside />

      <section class="login-main">
        <!-- 页面标题：除了给读屏一个页面名，也给 <main aria-labelledby> 一个落点。 -->
        <h1 id="page-title" class="login-title">登录</h1>
        <p class="login-hint">
          {{ feishuReady ? '用你的飞书账号，一次登录就能看到全部项目与工单。' : '用账号密码登录。' }}
        </p>

        <!-- 登录失败原因（后端送回 ?login_error=）。放在这里而不是密码表单里：
             飞书登录失败时密码表单是收起的，错误藏在折叠区里等于没显示。 -->
        <div v-if="error" class="login-error" role="alert">{{ error }}</div>

        <!-- 飞书是默认登录路径，账号密码是折叠的备用路径。
             所以飞书入口做成「入口卡」：图标 + 标题 + 说明 + 箭头，是这一侧的视觉主体；
             展开后的「登录」才是页面里唯一的实心按钮（权重留给真正要按的那一下）。
             卡片用 tint 底而不是实心品牌底：亮色下它仍是一块「色」，不与账号密码那侧的主按钮争。 -->
        <div class="login-entry" :class="{ 'login-entry--off': !feishuReady }">
          <YzButton
            variant="ghost"
            size="lg"
            class="login-btn-feishu"
            :loading="feishuLoading"
            :disabled="feishuLoading || !feishuReady"
            @click="startFeishu"
          >
            <span class="login-entry__mark"><FeishuMark :size="26" /></span>
            <span class="login-entry__text">
              <span class="login-entry__title">用飞书登录</span>
              <span class="login-entry__desc">用飞书账号直接进入，无需记密码</span>
            </span>
            <LucideArrowRight class="login-entry__arrow" :size="18" aria-hidden="true" />
          </YzButton>
        </div>

        <div v-if="feishuProblem" class="yz-banner yz-banner--warning login-notice" role="status">
          {{ feishuProblem }}
        </div>
        <p v-else class="yz-note login-note">需要管理员先开通你的飞书账号。</p>

        <div class="login-alt">
          <button
            type="button"
            class="login-alt-toggle"
            :aria-expanded="showPassword ? 'true' : 'false'"
            aria-controls="login-password-form"
            @click="showPassword = !showPassword"
          >
            {{ showPassword ? '收起账号密码登录' : '改用账号密码登录' }}
            <ChevronUp v-if="showPassword" :size="13" aria-hidden="true" />
            <ChevronDown v-else :size="13" aria-hidden="true" />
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
            <div class="yz-field-row">
              <label class="yz-field-label yz-field-label--required" for="login-username">账号</label>
              <YzInput
                id="login-username"
                v-model="username"
                name="username"
                autocomplete="username"
                autocapitalize="none"
                autocorrect="off"
                spellcheck="false"
                enterkeyhint="next"
                aria-required="true"
                :status="fieldError === 'username' ? 'error' : undefined"
                placeholder="输入你的登录账号"
                size="lg"
                @update:model-value="fieldError = ''"
              />
            </div>

            <div class="yz-field-row">
              <label class="yz-field-label yz-field-label--required" for="login-password">密码</label>
              <YzInput
                id="login-password"
                v-model="password"
                type="password"
                name="password"
                autocomplete="current-password"
                enterkeyhint="go"
                aria-required="true"
                show-password-on="click"
                :status="fieldError === 'password' ? 'error' : undefined"
                placeholder="输入密码"
                size="lg"
                @update:model-value="fieldError = ''"
              />
            </div>

            <YzButton
              id="login-password-submit"
              variant="primary"
              size="lg"
              class="login-submit"
              type="submit"
              :loading="loggingIn"
              :disabled="loggingIn"
            >
              登录
            </YzButton>

            <p class="yz-note login-back-note">登录后回到你刚才打开的页面。</p>
          </div>
        </form>
      </section>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 2rem 1.5rem;
  box-sizing: border-box;
  overflow: hidden;
}

/* 左右分栏：左边品牌与产品主张（深底 + 品牌 aurora），右边登录操作。
   外壳用玻璃（背后是特效层，没有数据），是 chrome 不是数据表面。 */
.login-shell {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: minmax(0, 23.75rem) minmax(0, 29.5rem);
  width: 100%;
  max-width: 53.25rem;
  /* 最小高度：左右两列等高，而高度由内容决定 —— 右侧表单变矮时，
   * 左侧品牌栏跟着变矮，内容就装不下了（实测右侧改成入口卡后，
   * 卡片高 410px，品牌栏内容要 530px，底部落款被裁）。
   * 32rem（512px）：品牌栏内容约 430px，落款贴底，中间留一段空白
   * 让 aurora 的紫色光斑露出来 —— 不是空白，是背景。 */
  min-height: min(32rem, 88vh);
  background: var(--yz-glass-bg);
  border: 1px solid var(--yz-glass-border);
  border-radius: var(--yz-radius-panel);
  box-shadow: var(--yz-shadow-popover);
  -webkit-backdrop-filter: blur(22px) saturate(1.5);
  backdrop-filter: blur(22px) saturate(1.5);
  overflow: hidden;
}

.login-main {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 2rem 1.75rem;
  background: var(--yz-card);
}
.login-title {
  margin: 0;
  color: var(--yz-ink);
  font-size: 1.375rem;
  font-weight: 600;
  letter-spacing: -0.02em;
}
.login-hint {
  margin: 0 0 0.5rem;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  line-height: 1.6;
}
.login-error {
  color: var(--yz-danger-strong);
  font-size: var(--yz-text-caption);
}
.login-btn-feishu,
.login-submit {
  width: 100%;
}

/* 飞书入口卡：这一侧的视觉主体。
   整块按钮（而不是一行文字）是为了给「主路径」一个重量 —— 账号密码是备用路径，
   折叠在下面。按钮本身仍是 ghost：卡片给了它结构，但不做成实心品牌块，
   免得跟展开后的「登录」主按钮抢。 */
.login-entry {
  border-radius: var(--yz-radius-panel);
  margin-bottom: 0.125rem;
}
.login-btn-feishu {
  display: flex;
  align-items: center;
  gap: 0.875rem;
  width: 100%;
  /* .yz-btn--lg 把高度钉死在 2.25rem（36px）：这张卡是两行文字 + 40px 标，
     padding 上下就吃掉 32px，36px 根本装不下 —— 标题贴顶、说明顶出边框。
     卡片高度交给内容，别再用固定高按钮。 */
  height: auto;
  padding: 1rem 1.25rem;
  border: 1px solid var(--yz-accent);
  border-radius: var(--yz-radius-panel);
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
  text-align: left;
  transition: background var(--yz-dur-fast) var(--yz-ease), border-color var(--yz-dur-fast) var(--yz-ease),
    transform var(--yz-dur-fast) var(--yz-ease);
}
.login-btn-feishu:hover:not(:disabled) {
  background: color-mix(in srgb, var(--yz-accent-tint) 68%, var(--yz-accent));
  border-color: var(--yz-accent-hover);
  color: var(--yz-accent-on-tint);
}
/* 飞书标识：官方三色标直接放，不套白方块 ——
   白底在暗色面板上是一块漂浮的亮砖，缩到 22px 时三色也糊成一团。 */
.login-entry__mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  width: 2.5rem;
  height: 2.5rem;
}
.login-entry__text {
  display: flex;
  flex-direction: column;
  gap: 0.3125rem;
  flex: 1 1 auto;
  min-width: 0;
}
.login-entry__title {
  color: var(--yz-accent-on-tint);
  font-size: var(--yz-text-body);
  font-weight: 600;
  letter-spacing: -0.01em;
}
.login-entry__desc {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  line-height: 1.45;
}
/* 暗色面板上，官方标里的深蓝（#133C9A）沉进底色里几乎看不见 ——
   整枚一起提亮，三个色相的相对关系不变（filter 是整体亮度，不是染色）。 */
:global(.dark) .login-entry__mark {
  filter: brightness(1.45) saturate(1.1);
}
.login-entry__arrow {
  flex: 0 0 auto;
  color: var(--yz-accent);
  transition: transform var(--yz-dur-fast) var(--yz-ease);
}
.login-btn-feishu:hover:not(:disabled) .login-entry__arrow {
  transform: translateX(3px);
}
/* 飞书不可用时（后端没配凭据）：整块降调，入口卡不再像可点的东西。
   不靠 .yz-btn:disabled 的 opacity: 0.5 —— 那层半透明会把这套已经降饱和的
   颜色再稀释一遍，标题和说明糊成一团（实测文字读不出来）。改成明确的三件事：
   底变平、边变淡、文字退到次要色；品牌标保留原色、只降不透明度 ——
   它才是最先被认出来的。 */
.login-entry--off .login-btn-feishu {
  background: var(--yz-panel);
  border-color: var(--yz-line);
  color: var(--yz-ink-ghost);
  opacity: 1;
  cursor: not-allowed;
}
.login-entry--off .login-entry__mark {
  /* 保留品牌色、只降不透明度：灰度滤镜会把三色标压成一团灰块，
     辨认不出是飞书 —— 那正是这枚标存在的理由。 */
  opacity: 0.45;
}
.login-entry--off .login-entry__title {
  color: var(--yz-ink-soft);
}
.login-entry--off .login-entry__desc {
  color: var(--yz-ink-ghost);
}
.login-entry--off .login-entry__arrow {
  color: var(--yz-ink-faint);
}

.login-note,
.login-back-note {
  margin: 0;
}
.login-notice {
  margin: 0;
  font-size: var(--yz-text-caption);
  line-height: 1.55;
}
.login-fields {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}
.login-fields .yz-field-row {
  margin: 0;
}

/* 备用路径的展开开关：像一个链接，不像一个主按钮。 */
.login-alt {
  padding-top: 0.5rem;
  border-top: 1px solid var(--yz-line);
}
/* 备用路径的展开开关：像一个链接，不像一个主按钮。
   用 on-tint 那一档而不是 accent：暗色下 accent(#6ea0ff) 压暗面板只有 3.79:1，
   on-tint(#8fb6ff) 是 8.2:1。 */
.login-alt-toggle {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  min-height: 1.75rem;
  margin-left: -0.25rem;
  padding: 0 0.25rem;
  border: 0;
  border-radius: var(--yz-radius-control);
  background: none;
  color: var(--yz-accent-on-tint);
  font: inherit;
  font-size: var(--yz-text-caption);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.login-alt-toggle:hover {
  color: var(--yz-accent-hover);
}

@media (max-width: 760px) {
  .login-page {
    align-items: flex-start;
    padding: 1rem;
  }
  .login-shell {
    grid-template-columns: minmax(0, 1fr);
    max-width: 29.5rem;
  }
}
</style>
