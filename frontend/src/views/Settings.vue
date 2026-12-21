<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">设置</h2>
        <p class="pm-page-sub">账号与登录状态，以及管理入口。</p>
      </div>
    </header>

    <div class="settings-grid" :class="{ 'settings-grid--single': !isLead }">
      <div class="pm-card settings-card settings-card--wide">
        <div class="settings-login-grid">
          <div class="settings-login-main">
            <div class="pm-card-head">
              <h3 class="pm-card-title">登录状态</h3>
              <span v-if="me" class="settings-who">
                <span class="pm-dot settings-who-dot" aria-hidden="true" />
                已登录：{{ me.name }}（{{ roleLabel(me.role) }}）
              </span>
              <span v-else class="settings-who">未登录</span>
            </div>
            <p class="settings-login-note">
              登录成功后后端会种 <code>pmtool_session</code> Cookie 并跳回本页。
            </p>
            <div class="settings-actions">
              <n-button
                :type="me ? 'default' : 'primary'"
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
            </div>
          </div>

          <div v-if="isMock" class="settings-panel settings-mock">
            <h4 class="settings-panel-title">mock 身份</h4>
            <label class="field-label" for="mock-open-id">
              以谁的身份登录（须已在 users 表里）
            </label>
            <n-input
              :input-props="{ id: 'mock-open-id' }"
              v-model:value="mockOpenId"
              placeholder="feishu_open_id，例如 ou_me_pm"
            />
            <p class="settings-panel-note">
              仅本地开发用：直接指定身份，跳过授权。正式使用请走登录页的飞书登录。
            </p>
          </div>
          <div v-else class="settings-panel settings-login-facts">
            <h4 class="settings-panel-title">登录方式</h4>
            <dl class="settings-fact-list">
              <div><dt>默认</dt><dd>飞书 OAuth</dd></div>
              <div><dt>备用</dt><dd>账号密码</dd></div>
              <div><dt>会话</dt><dd><code>pmtool_session</code> Cookie</dd></div>
            </dl>
          </div>
        </div>
      </div>

      <div v-if="isLead" class="pm-card settings-card settings-link-card">
        <div class="settings-card-head">
          <span class="settings-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4.5 10a5.5 5.5 0 1 0 1.7-3.9" />
              <path d="M4.5 4.8v3h3" />
            </svg>
          </span>
          <div>
            <h3 class="pm-card-title">纠错</h3>
            <p class="settings-kicker">业绩口径 · 仅 lead</p>
          </div>
        </div>
        <p class="settings-desc">
          改业绩口径（责任归属、严重度、修复/验证时间、打回时间）。
          原值不覆盖，另写新记录并留审计。理由必填，仅 lead 可用。
        </p>
        <n-button @click="goCorrections">打开纠错页</n-button>
      </div>

      <div class="pm-card settings-card settings-link-card">
        <div class="settings-card-head">
          <span class="settings-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M10 3.2a4.2 4.2 0 0 0-4.2 4.2c0 3.4-1.4 4.4-1.4 4.4h11.2s-1.4-1-1.4-4.4A4.2 4.2 0 0 0 10 3.2Z" />
              <path d="M8.4 14.8a1.7 1.7 0 0 0 3.2 0" />
            </svg>
          </span>
          <div>
            <h3 class="pm-card-title">通知订阅</h3>
            <p class="settings-kicker">人 × 事件类型</p>
          </div>
        </div>
        <p class="settings-desc">
          按「人 × 事件类型」订阅你要收到的通知，并查看通知的发送记录与失败原因。
        </p>
        <n-button @click="goNotifications">打开通知设置</n-button>
      </div>

      <div v-if="isLead" class="pm-card settings-card settings-link-card">
        <div class="settings-card-head">
          <span class="settings-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="10" cy="7" r="3" />
              <path d="M4 16c.6-3 3-4.6 6-4.6s5.4 1.6 6 4.6" />
            </svg>
          </span>
          <div>
            <h3 class="pm-card-title">人员管理</h3>
            <p class="settings-kicker">账号与角色</p>
          </div>
        </div>
        <p class="settings-desc">
          建号、改角色、停用启用、重置密码。人员列表在独立页面，
          只有 lead 能操作（角色是权限的根）。
        </p>
        <n-button @click="goUsers">打开人员列表</n-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api/index.js'
import { clearUser, currentUser, setUser } from '../auth.js'
import { notify } from '../feedback.js'

const router = useRouter()
const ROLE_LABELS = { dev: '研发', pm: 'PM', qa: '验收', lead: 'Lead' }
function roleLabel(role) {
  return ROLE_LABELS[role] || role || ''
}
const me = ref(null)
const isLead = computed(() => (me.value || currentUser.value)?.role === 'lead')
const mockOpenId = ref('')
/**
 * mock 模式（后端 FEISHU_MOCK=1）才允许「以谁的身份登录」。
 *
 * 原来这里是写死的 true —— 于是在**非 mock 部署**里这个输入框照样显示，
 * 而后端的 mock 后端确实接受 as_user，任何登录用户都能用别人的
 * feishu_open_id 登录（身份伪造入口）。
 * 问一次后端 /api/auth/mode：这个接口早就存在，前端只是没调用。
 */
const isMock = ref(false)
const loggingIn = ref(false)
const loggingOut = ref(false)
const refreshing = ref(false)

function goUsers() {
  router.push('/users')
}

function goNotifications() {
  router.push('/notifications')
}

function goCorrections() {
  router.push('/corrections')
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
    // 会话 token 与 Cookie 都要清：只清一边会变成「假登出」
    localStorage.removeItem('pmtool_session')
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

/**
 * 问后端当前是不是 mock 模式（FEISHU_MOCK=1）。
 * 问不到就当**不是** mock：宁可少显示一个开发用的输入框，
 * 也不能在真实部署里留一个身份伪造入口。
 */
async function loadAuthMode() {
  try {
    const mode = await api.authMode()
    isMock.value = Boolean(mode?.mock)
  } catch {
    isMock.value = false
  }
}

onMounted(async () => {
  // 登录回调 302 回来后带着 ?login=ok，清掉 query 并刷新登录态
  const params = new URLSearchParams(window.location.search)
  const fromLogin = params.get('login')
  if (fromLogin) {
    window.history.replaceState({}, '', '/settings')
  }
  await loadAuthMode()
  await refreshMe()
  if (me.value && fromLogin) {
    // 只在真的从登录回调回来时提示一次；平时进设置页不该每次弹「已登录」
    notify.success(`已登录：${me.value.name}`)
    // 从登录页过来的（跳去飞书前记了原地址）：登完回原页
    const saved = sessionStorage.getItem('pmtool_login_redirect')
    sessionStorage.removeItem('pmtool_login_redirect')
    if (saved && saved.startsWith('/') && saved !== '/login') {
      router.replace(saved)
      return
    }
  }
})
</script>

<style scoped>
.settings-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--pm-gap-16);
  align-items: stretch;
}
.settings-grid--single {
  grid-template-columns: minmax(0, 560px);
}
.settings-grid--single .settings-login-grid {
  grid-template-columns: 1fr;
}
.settings-grid .pm-card {
  margin-bottom: 0;
}
.settings-card--wide {
  grid-column: 1 / -1;
}
.settings-card .pm-card-head {
  margin-bottom: var(--pm-gap-8);
}
.settings-login-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(300px, 400px);
  gap: var(--pm-gap-24);
  align-items: start;
}
.settings-login-note {
  margin: 0;
  font-size: var(--pm-text-caption);
  line-height: 1.6;
  color: var(--pm-ink-ghost);
}
.settings-panel {
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  background: var(--pm-canvas);
  padding: var(--pm-gap-12) var(--pm-gap-14);
}
.settings-panel-title {
  margin: 0 0 var(--pm-gap-8);
  font-size: var(--pm-text-caption);
  font-weight: 600;
  letter-spacing: 0.05em;
  color: var(--pm-ink-ghost);
}
.settings-panel-note {
  margin: 6px 0 0;
  font-size: var(--pm-text-caption);
  line-height: 1.55;
  color: var(--pm-ink-ghost);
}
.settings-login-facts .settings-panel-title {
  margin-bottom: var(--pm-gap-10);
}
.settings-fact-list {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.settings-fact-list > div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--pm-gap-8);
}
.settings-fact-list dt {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.settings-fact-list dd {
  margin: 0;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
  text-align: right;
}
.settings-card-head {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
  margin-bottom: var(--pm-gap-10);
}
.settings-icon {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  flex: none;
  background: var(--pm-accent-subtle);
  color: var(--pm-accent);
}
.settings-kicker {
  margin: 2px 0 0;
  font-size: var(--pm-text-micro);
  line-height: 1.4;
  color: var(--pm-ink-ghost);
}
.settings-desc {
  margin: 0 0 var(--pm-gap-14);
  font-size: var(--pm-text-body);
  line-height: 1.65;
  color: var(--pm-ink-faint);
}
.settings-link-card {
  display: flex;
  flex-direction: column;
  transition: border-color var(--pm-dur) var(--pm-ease),
    box-shadow var(--pm-dur) var(--pm-ease),
    transform var(--pm-dur) var(--pm-ease);
}
.settings-link-card:hover {
  border-color: var(--pm-line-strong);
  box-shadow: var(--pm-shadow-card-hover);
  transform: translateY(-1px);
}
.settings-link-card .n-button {
  margin-top: auto;
  align-self: flex-start;
}
.settings-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--pm-gap-8);
  margin: var(--pm-gap-14) 0 0;
}
.settings-who {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.settings-who-dot {
  background: var(--pm-state-done);
}
@media (max-width: 980px) {
  .settings-grid {
    grid-template-columns: 1fr;
  }
  .settings-login-grid {
    grid-template-columns: 1fr;
  }
}
</style>
