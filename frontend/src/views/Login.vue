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
 * 飞书这条路走不通时统一走这里：记下原因、把入口卡降为次要，
 * 并**把账号密码表单直接展开**。
 *
 * 为什么自动展开：飞书不可用时账号密码是唯一能走的路，
 * 不该还折叠在「改用账号密码登录」后面让人猜哪条路是活的。
 * 展开后它就是这一侧唯一可操作的区域（实心主按钮），层级才对；
 * 同时开关本身也隐藏（`v-if="feishuReady"`）—— 没有主次可切换，
 * 「收起」更没有意义。
 *
 * 三种不可用原因（凭据没配 / 后端版本对不上 / 连不上服务端）都走这里，
 * 以后加第四种也不会漏掉「展开表单」这一步。
 */
function markFeishuUnavailable(reason) {
  feishuReady.value = false
  feishuProblem.value = reason
  showPassword.value = true
}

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
      if (mode.feishu_ready) {
        feishuReady.value = true
      } else {
        markFeishuUnavailable(
          '飞书登录未就绪：服务端没配飞书应用凭据（FEISHU_APP_ID / FEISHU_APP_SECRET），请联系管理员。',
        )
      }
    } else {
      // 老版本后端：没有 feishu_ready 字段 —— 是版本对不上，不是凭据没配
      markFeishuUnavailable(
        '飞书登录不可用：服务端版本与前端不匹配（/api/auth/mode 缺 feishu_ready 字段）。' +
          '请把后端重启到同一版本。',
      )
    }
  } catch {
    markFeishuUnavailable(
      '飞书登录不可用：连不上服务端（/api/auth/mode 请求失败）。请检查后端是否在运行。',
    )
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

        <!-- 飞书不可用时（feishuProblem）这份提示**已经**说清「为什么」和「怎么办」，
             不要再补一行「需要管理员先开通你的飞书账号」—— 那是同一条信息的第二种说法，
             而且它写死在「管理员没开通」这个原因上，对后端版本不匹配、连不上服务端
             这些情况根本不对。提示只在真的出问题时出现，平时这一侧保持安静。
             位置在入口卡**下面**：先看见那张降了调的卡，再读到它为什么不可用。 -->
        <div v-if="feishuProblem" class="yz-banner yz-banner--warning login-notice" role="status">
          {{ feishuProblem }}
        </div>

        <!-- 备用路径的展开开关只在飞书可用时才有意义：那时飞书是主路径、
             账号密码是折叠的备用。飞书不可用时它就是唯一能走的路，
             「收起/改用」两个方向都不成立，开关连同分隔线一起去掉。 -->
        <div v-if="feishuReady" class="login-alt">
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
  /* 外壳高度由 min-height 撑到 512px（左栏内容决定的），右侧内容默认只有
     约 300px —— 底部空出 200 多 px，看着像没做完。让内容在外壳里垂直居中，
     空白均分到上下，两侧的分界线就对上了。
     内容超高时（矮视口 / 展开密码表单）自动退回顶对齐，开始处留白不丢。 */
  justify-content: center;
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
/* 飞书不可用时（后端没配凭据 / 版本对不上 / 连不上服务端）：
   这张卡**不该再是这一侧的主体**。主路径是账号密码了，卡片必须退到后面去，
   否则用户第一眼还是先盯着飞书卡、把「用飞书登录」当成能点的东西。
   所以不只是「降调」，而是换一档权重：
   - 底从 tint 换成面板底（不再是一种「色」，就是一块背景）；
   - 边走 --yz-line（1px 细线）而不是品牌描边；
   - 整体缩高一档（padding 收 0.75rem），像一行说明而不像一张卡；
   - 文字退到次要色，品牌标只留 0.4 的形，箭头淡到几乎消失。
   不靠 .yz-btn:disabled 的 opacity: 0.5 —— 那层半透明叠在这套已经降调的颜色上
   会再稀释一遍，标题和说明糊成一团（实测文字读不出来）。 */
.login-entry--off .login-btn-feishu {
  padding: 0.75rem 1rem;
  background: var(--yz-panel);
  border-color: var(--yz-line);
  color: var(--yz-ink-ghost);
  opacity: 1;
  cursor: not-allowed;
}
.login-entry--off .login-entry__mark {
  /* 保留品牌色、只降不透明度：灰度滤镜会把三色标压成一团灰块，
     辨认不出是飞书 —— 那正是这枚标存在的理由。 */
  opacity: 0.4;
  transform: scale(0.8);
}
/* 文字色保持上一版的 --yz-ink-soft / --yz-ink-ghost：浅色下 faint 反而比
   ghost 更深（7.07 vs 5.71），拿它给说明降调会适得其反。降权靠结构与描边，
   不靠把字戳得更淡 —— 这层字是用户唯一能读到的「为什么不可用」。 */
.login-entry--off .login-entry__title {
  color: var(--yz-ink-soft);
  font-weight: 500;
}
.login-entry--off .login-entry__desc {
  color: var(--yz-ink-ghost);
}
.login-entry--off .login-entry__arrow {
  color: var(--yz-ink-ghost);
  opacity: 0.45;
}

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
