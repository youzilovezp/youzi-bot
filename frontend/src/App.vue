<script setup>
/**
 * 应用外壳：侧栏 + 内容区 + 全局反馈宿主。
 *
 * 2026-12-30 重做（naive-ui → Reka UI）：侧栏抽到 AppSider.vue，
 * 导航定义抽到 navigation.js，这里只管装配与跨页面的状态
 * （主题、新手引导、登出、窄屏抽屉）。
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { LucideMenu, LucideX } from '@lucide/vue'
import AppSider from './components/AppSider.vue'
import HelpModal from './components/HelpModal.vue'
import OnboardingTour from './components/OnboardingTour.vue'
import YzConfirmHost from './components/ui/YzConfirmHost.vue'
import YzToaster from './components/ui/YzToaster.vue'
import { notify, toastManager } from './feedback.js'
import { clearUser, currentUser } from './auth.js'
import api from './api/index.js'
import {
  applyStoredTheme,
  resolveTheme,
  setTheme,
  storedTheme,
  watchSystemTheme,
  THEME_DARK,
  THEME_LIGHT,
  THEME_SYSTEM,
} from './theme.js'
import { dismissOnboarding, maybeAutoStartOnboarding } from './onboarding.js'

const route = useRoute()
const router = useRouter()

/** 登录页等公开页面：不画侧边导航（未登录时菜单无可去之处） */
const isPublic = computed(() => Boolean(route.meta?.public))

/* ── 主题 ───────────────────────────────────────────────────────────── */

/** 当前实际主题（'light' / 'dark'）—— 给切换按钮选图标 */
const currentTheme = ref(resolveTheme())

let stopSystemWatch = null

onMounted(() => {
  applyStoredTheme()
  currentTheme.value = resolveTheme()
  stopSystemWatch = watchSystemTheme((theme) => {
    currentTheme.value = theme
  })
})

onUnmounted(() => {
  stopSystemWatch?.()
})

/**
 * 切换主题：三态循环「跟随系统 → 亮色 → 深色」。
 *
 * 不是二元开关：'system' 这一档是「不锁死」，系统切了界面跟着切。
 * 塞进 on/off 就再也表达不出「我想跟系统走」这个偏好了。
 */
function cycleTheme() {
  const order = [THEME_SYSTEM, THEME_LIGHT, THEME_DARK]
  const next = order[(order.indexOf(storedTheme()) + 1) % order.length]
  currentTheme.value = setTheme(next)
  notify.info(
    next === THEME_SYSTEM ? '主题：跟随系统' : next === THEME_LIGHT ? '主题：亮色' : '主题：深色'
  )
}

/* ── 登出 ───────────────────────────────────────────────────────────── */

const loggingOut = ref(false)

async function logout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    await api.logout()
  } catch {
    /* 登出接口失败也清本地态，避免卡在「已登录」 */
  } finally {
    localStorage.removeItem('pmtool_session')
    clearUser()
    loggingOut.value = false
  }
  notify.success('已登出')
  router.replace('/login')
}

/* ── 用法说明 ───────────────────────────────────────────────────────── */

const helpOpen = ref(false)

/* ── 窄屏导航抽屉 ───────────────────────────────────────────────────── */

const mobileNavOpen = ref(false)

function onGlobalKeydown(e) {
  if (e.key === 'Escape') mobileNavOpen.value = false
}

onMounted(() => window.addEventListener('keydown', onGlobalKeydown))
onUnmounted(() => window.removeEventListener('keydown', onGlobalKeydown))

watch(
  () => route.path,
  () => {
    mobileNavOpen.value = false
  }
)

/* ── 新手引导 ───────────────────────────────────────────────────────── */

let onboardingTimer = 0

/**
 * 登录后进业务页时，按「设置 → 新手引导」的开关与是否看过决定弹不弹。
 * 等半秒再弹，让首屏标题和导航先渲染出来 —— 引导要指着它们讲。
 */
watch(
  () => [Boolean(route.meta?.public), Boolean(currentUser.value)],
  ([isPublicRoute, loggedIn]) => {
    clearTimeout(onboardingTimer)
    if (!loggedIn) {
      // 登出：正开着的引导也收掉，但不算「已看过」
      dismissOnboarding()
      return
    }
    if (isPublicRoute) return
    onboardingTimer = setTimeout(() => maybeAutoStartOnboarding(), 500)
  },
  { immediate: true }
)

onUnmounted(() => clearTimeout(onboardingTimer))

/* ── 路由标题 ───────────────────────────────────────────────────────── */

watch(
  () => route.meta?.title,
  (title) => {
    const base = 'you.zi 研发过程管理'
    document.title = title ? `${title} · ${base}` : base
  },
  { immediate: true }
)

/** 跳到主内容（读屏跳转链） */
function focusMain() {
  const main = document.querySelector('main[data-main]')
  if (!main) return
  main.classList.add('yz-main--kbd')
  main.focus()
}
</script>

<template>
  <YzToaster :manager="toastManager">
    <a class="skip-link" href="#main-content" @click.prevent="focusMain">跳到主内容</a>

    <div class="yz-shell">
      <AppSider
        v-if="!isPublic"
        :open="mobileNavOpen"
        :theme="currentTheme"
        :logging-out="loggingOut"
        @close="mobileNavOpen = false"
        @help="helpOpen = true"
        @cycle-theme="cycleTheme"
        @logout="logout"
      />

      <div class="yz-shell__main">
        <!-- 窄屏顶栏：侧栏收进抽屉，这里保留品牌与菜单开关 -->
        <div v-if="!isPublic" class="yz-mobile-bar">
          <span class="yz-mobile-bar__brand">
            <img class="yz-mobile-bar__mark" src="/favicon.svg" alt="" width="24" height="24" />
            you.zi
          </span>
          <button
            type="button"
            class="yz-mobile-bar__btn"
            :aria-expanded="mobileNavOpen"
            aria-controls="app-sider"
            :aria-label="mobileNavOpen ? '关闭导航菜单' : '打开导航菜单'"
            @click="mobileNavOpen = !mobileNavOpen"
          >
            <LucideX v-if="mobileNavOpen" :size="18" aria-hidden="true" />
            <LucideMenu v-else :size="18" aria-hidden="true" />
          </button>
        </div>

        <div v-if="mobileNavOpen" class="yz-scrim" aria-hidden="true" @click="mobileNavOpen = false"></div>

        <!-- 内容滚动容器：路由的滚动还原按 [data-scroll-container] 找它 -->
        <div class="yz-shell__scroll" data-scroll-container>
          <!-- aria-labelledby 指向各视图的页面标题（id="page-title"）：
               路由切换后焦点被移到这里，读屏要能报出「这是哪一页」。 -->
          <main
            id="main-content"
            data-main
            tabindex="-1"
            class="yz-main"
            :class="{
              'yz-main--public': isPublic,
              'yz-main--board': route.path === '/board',
            }"
            aria-labelledby="page-title"
          >
            <router-view />
          </main>
        </div>
      </div>
    </div>

    <HelpModal v-model:show="helpOpen" />
    <OnboardingTour />
    <YzConfirmHost />
  </YzToaster>
</template>
