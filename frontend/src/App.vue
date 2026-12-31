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
import { restoreScrollNow } from './router.js'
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

/**
 * 当前**实际**主题（'light' / 'dark'）—— 偏好解析后的结果。
 *
 * 侧栏用它说的两件事：按钮图标选哪一个（其实按偏好选，见 themePref）、
 * 「跟随系统」那一档现在看起来偏哪边。
 */
const currentTheme = ref(resolveTheme())

/**
 * 当前**偏好**（'system' / 'light' / 'dark'）—— 给切换按钮的文案用。
 *
 * 为什么要单开一个 ref：偏好是三态（跟随系统 / 亮色 / 深色），实际主题只有两态。
 * 之前侧栏自己去读 localStorage 算文案 —— 那不是响应式的，computed 只算一次，
 * 切换之后按钮的 aria-label 一直停在旧值（实测点三次都显示「当前亮色」）。
 */
const themePref = ref(storedTheme())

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
 *
 * 不弹吐司：切主题是「随手点一下」的操作，每次都弹一条消息打断视线 ——
 * 尤其在侧栏底部，点完还要把视线移回收尾的位置。状态由三件事表达：
 * 图标（月亮 / 太阳 / 显示器）、按钮的 aria-label、悬停时的 title。
 */
function cycleTheme() {
  const order = [THEME_SYSTEM, THEME_LIGHT, THEME_DARK]
  const next = order[(order.indexOf(storedTheme()) + 1) % order.length]
  currentTheme.value = setTheme(next)
  themePref.value = next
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

/**
 * 退场前把旧页的 #page-title id 摘掉。
 *
 * 为什么：路由过渡期间新旧两页同时在场，而两页都有 `id="page-title"`
 * （登录页是 h1，业务页是 h2）—— 同一个 id 出现两次，页面里就出现
 * 两个 #page-title。后果有两条：
 *   1. `<main aria-labelledby="page-title">` 指向哪个不确定，读屏报页名会飘；
 *   2. 回归脚本按 `#page-title` 取标题时报「strict mode violation: resolved to 2 elements」。
 *
 * 摘 id 而不是摘元素：元素还要播退场动画，摘了就看不到淡出了。
 * 退场结束后旧页被移除，id 自然消失。
 */
function onBeforeLeave() {
  const el = document.getElementById('page-title')
  if (el) el.removeAttribute('id')
}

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
        :theme-pref="themePref"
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
            <!--
              路由切换用 Vue 的 <Transition> 做「旧页退场 → 新页入场」。

              为什么不用原生 View Transitions（document.startViewTransition）：
              它的快照必须在同一个同步回调里拍到「改之前」和「改之后」两个状态。
              Vue Router 的页面是动态 import 的，DOM 更新发生在异步微任务里，
              回调返回时新页面还没挂上 —— 拍到的「改之后」还是旧页面，
              过渡等于没播（实测 view-transition:start 事件一次都不触发）。
              Vue 的 <Transition> 由框架接管两个组件实例的生命周期，
              退场与入场都落在框架的渲染节奏里，能真正演出来。

              不用 mode="out-in"：那会让旧页**完全退场后**才装新页，
              中间有 120ms 的空窗 —— 屏幕上是空白，回归脚本也抓到了
              （pathname 已变但 #page-title 还不存在）。
              默认模式下两页同时在场、新页在上层，退场只是它逐渐透明，
              用户看到的是交叉淡入，没有空窗。

              key 用 path 而不是 fullPath：
              同页改 query（切筛选、切 tab）是「同一张页面换了内容」，
              不该重挂组件 —— 重挂会丢状态并重新拉一遍数据。
              fullPath 做 key 时切筛选会整个页面重建（实测卡顿 + 数据闪回）。
              path 做 key 只有换页面才换实例，Vue 的 <Transition> 才能
              分别挂上 enter / leave class（没有 key 时 Vue 复用同一个
              DOM 节点，退场动画一次都没出现过）。

              必须用 router-view 的 slot 语法：Vue Router 4 里
              `<router-view>` 直接放在 `<transition>` 里会告警
              「can no longer be used directly inside <transition>」，
              过渡根本不会生效（实测侧栏项数为 0，页面不渲染）。

              @after-enter 触发滚动还原：过渡期间页面结构是「半成品」
              （退场页脱离文档流、新页数据还没到），这时候算锚点必然算错。
            -->
            <router-view v-slot="{ Component }">
              <Transition
                name="yz-page"
                @before-leave="onBeforeLeave"
                @after-enter="restoreScrollNow"
              >
                <component :is="Component" :key="route.path" />
              </Transition>
            </router-view>
          </main>
        </div>
      </div>
    </div>

    <HelpModal v-model:show="helpOpen" />
    <OnboardingTour />
    <YzConfirmHost />
  </YzToaster>
</template>
