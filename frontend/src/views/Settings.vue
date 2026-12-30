<template>
  <div>
    <header class="yz-page-head">
      <div class="yz-page-head__main">
        <h2 id="page-title" class="yz-page-head__title">设置</h2>
        <p class="yz-page-head__sub">账号与使用偏好。</p>
      </div>
    </header>

    <div class="settings-grid">
      <div class="yz-card">
        <div class="yz-card__head">
          <h3 class="yz-card__title">新手引导</h3>
          <span class="settings-who">{{ onboardingEnabled ? '已开启' : '已关闭' }}</span>
        </div>
        <div class="yz-card__body">
          <div class="guide-row">
            <div class="guide-copy">
              <p class="guide-lead">第一次进入时，用 5 步带你认一遍主要入口。</p>
              <p class="guide-sub">关闭后不再自动弹出，随时可以在这里重新打开。</p>
            </div>
            <YzSwitch
              :model-value="onboardingEnabled"
              aria-label="新手引导"
              @update:model-value="onToggleGuide"
            />
          </div>
          <div class="settings-actions">
            <YzButton @click="startOnboarding">重新播放引导</YzButton>
          </div>
        </div>
      </div>

      <div class="yz-card">
        <div class="yz-card__head">
          <h3 class="yz-card__title">登录状态</h3>
          <span v-if="me" class="settings-who">
            <i class="yz-dot settings-who-dot" aria-hidden="true" />
            已登录：{{ me.name }}（{{ me.is_admin ? `管理员 · ${roleLabel(me.role)}` : roleLabel(me.role) }}）
          </span>
          <span v-else class="settings-who">未登录</span>
        </div>
        <div class="yz-card__body">
          <div class="settings-login-grid">
            <div>
              <p class="guide-sub">登出后当前会话立即失效，需要重新登录。</p>
              <div class="settings-actions">
                <YzButton
                  v-if="me"
                  :loading="loggingOut"
                  :disabled="loggingOut"
                  @click="logout"
                >
                  登出
                </YzButton>
              </div>
            </div>

            <div class="settings-panel">
              <h4 class="settings-panel-title">登录方式</h4>
              <dl class="settings-fact-list">
                <div><dt>默认</dt><dd class="settings-fact-list__feishu"><FeishuMark :size="14" />飞书 OAuth</dd></div>
                <div><dt>备用</dt><dd>账号密码</dd></div>
              </dl>
            </div>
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
import YzButton from '../components/ui/YzButton.vue'
import YzSwitch from '../components/ui/YzSwitch.vue'
import FeishuMark from '../components/FeishuMark.vue'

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
/* 两张卡一行；设置页只有两项，窄屏叠成一条 */
.settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1rem;
  align-items: start;
}
@media (max-width: 980px) {
  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
.guide-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
.guide-copy {
  min-width: 0;
}
.guide-lead {
  margin: 0 0 0.25rem;
  font-size: var(--yz-text-body);
  color: var(--yz-ink-soft);
}
.guide-sub {
  margin: 0;
  font-size: var(--yz-text-caption);
  line-height: 1.6;
  color: var(--yz-ink-ghost);
}
.settings-login-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1rem;
  align-items: start;
}
.settings-panel {
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-control);
  background: var(--yz-base);
  padding: 0.75rem 0.875rem;
}
.settings-panel-title {
  margin: 0 0 0.5rem;
  font-size: var(--yz-text-caption);
  font-weight: 600;
  color: var(--yz-ink-soft);
}
.settings-fact-list {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}
.settings-fact-list > div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.5rem;
}
.settings-fact-list dt {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-faint);
}
.settings-fact-list dd {
  margin: 0;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
  text-align: right;
}
/* 带飞书标识的那一行：dd 变成 flex，图标才排得开 */
.settings-fact-list__feishu {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.375rem;
}
.settings-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin: 0.875rem 0 0;
}
.settings-who {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}
.settings-who-dot {
  background: var(--yz-state-done);
}
</style>
