<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">设置</h2>
        <p class="pm-page-sub">账号与使用偏好。</p>
      </div>
    </header>

    <div class="settings-grid settings-grid--single">
      <div class="pm-card settings-card settings-card--wide">
        <div class="pm-card-head">
          <h3 class="pm-card-title">新手引导</h3>
          <span class="settings-who">{{ onboardingEnabled ? '已开启' : '已关闭' }}</span>
        </div>
        <div class="guide-row">
          <div class="guide-copy">
            <p class="guide-lead">第一次进入时，用 5 步带你认一遍主要入口。</p>
            <p class="guide-sub">关闭后不再自动弹出，随时可以在这里重新打开。</p>
          </div>
          <n-switch
            :value="onboardingEnabled"
            aria-label="新手引导"
            @update:value="onToggleGuide"
          />
        </div>
        <div class="settings-actions">
          <n-button size="small" @click="startOnboarding">重新播放引导</n-button>
        </div>
      </div>

      <div class="pm-card settings-card settings-card--wide">
        <div class="settings-login-grid">
          <div class="settings-login-main">
            <div class="pm-card-head">
              <h3 class="pm-card-title">登录状态</h3>
              <span v-if="me" class="settings-who">
                <span class="pm-dot settings-who-dot" aria-hidden="true" />
                已登录：{{ me.name }}（{{ me.is_admin ? `管理员 · ${roleLabel(me.role)}` : roleLabel(me.role) }}）
              </span>
              <span v-else class="settings-who">未登录</span>
            </div>
            <div class="settings-actions">
              <n-button v-if="me" :loading="loggingOut" :disabled="loggingOut" @click="logout">
                登出
              </n-button>
            </div>
          </div>

          <div class="settings-panel settings-login-facts">
            <h4 class="settings-panel-title">登录方式</h4>
            <dl class="settings-fact-list">
              <div><dt>默认</dt><dd>飞书 OAuth</dd></div>
              <div><dt>备用</dt><dd>账号密码</dd></div>
            </dl>
          </div>
        </div>
      </div>

    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api/index.js'
import { clearUser, setUser } from '../auth.js'
import { ROLE_LABELS } from '../terms.js'
import { notify } from '../feedback.js'
import {
  onboardingEnabled,
  setOnboardingEnabled,
  startOnboarding,
} from '../onboarding.js'

const router = useRouter()
function roleLabel(role) {
  return ROLE_LABELS[role] || role || ''
}
const me = ref(null)
const loggingOut = ref(false)

/** 开关：关掉只停自动弹出；打开时顺手放一遍，让用户马上知道它是什么 */
function onToggleGuide(value) {
  setOnboardingEnabled(value)
  if (value) startOnboarding()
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
  try {
    me.value = await api.me()
    setUser(me.value)
  } catch {
    me.value = null
    clearUser()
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
.guide-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-16);
}
.guide-copy {
  min-width: 0;
}
.guide-lead {
  margin: 0 0 var(--pm-gap-4);
  font-size: var(--pm-text-body);
  color: var(--pm-ink-soft);
}
.guide-sub {
  margin: 0;
  font-size: var(--pm-text-caption);
  line-height: 1.6;
  color: var(--pm-ink-ghost);
}
.settings-login-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(300px, 400px);
  gap: var(--pm-gap-24);
  align-items: start;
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
  color: var(--pm-ink-soft);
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
  color: var(--pm-ink-faint);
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
  color: var(--pm-accent-on-tint);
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
