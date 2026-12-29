<template>
  <n-config-provider
    :theme-overrides="themeOverrides"
    :locale="zhCN"
    :date-locale="dateZhCN"
  >
    <!--
      提示放右下角，不放默认的顶部中央：
      顶部中央正好压在工具栏的「建项目」这类主操作按钮上（实测截图）。
      右下角不挡任何主要操作。
    -->
    <n-message-provider placement="bottom-right">
      <n-dialog-provider>
        <!-- 把 provider 句柄绑到 feedback.js，任何地方 import 即用 -->
        <FeedbackBridge />
        <a class="skip-link" href="#main-content" @click.prevent="focusMain">
          跳到主内容
        </a>
        <n-layout has-sider class="app-layout">
          <!-- 登录页不显示侧边导航：未登录时菜单无可去之处 -->
          <n-layout-sider
            v-if="!isPublic"
            id="app-sider"
            width="240"
            bordered
            class="app-sider"
            :class="{ 'app-sider--open': mobileNavOpen }"
            :content-style="{ display: 'flex', flexDirection: 'column' }"
          >
            <div class="brand">
              <img class="brand-mark" src="/favicon.svg" alt="" width="30" height="30" />
              <span class="brand-text">
                <span class="brand-name">you.zi</span>
                <span class="brand-sub">研发过程管理</span>
              </span>
              <button
                type="button"
                class="sider-close"
                aria-label="关闭导航菜单"
                @click="mobileNavOpen = false"
              >
                <svg
                  viewBox="0 0 16 16"
                  width="16"
                  height="16"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.5"
                  stroke-linecap="round"
                  aria-hidden="true"
                >
                  <path d="m4 4 8 8M12 4l-8 8" />
                </svg>
              </button>
            </div>
            <n-menu
              class="app-menu"
              :options="menuOptions"
              :value="activeKey"
              aria-label="主导航"
              @update:value="onMenu"
              @keydown="onMenuKeydown"
            />
            <!-- 侧栏底部：身份行（无框）+ 同一行次级操作（口径说明 / 退出登录） -->
            <div class="sider-foot">
              <div v-if="currentUser" class="sider-user">
                <span class="sider-avatar" aria-hidden="true">{{ userInitial }}</span>
                <span class="sider-user-text">
                  <span class="sider-user-name">{{ currentUser.name }}</span>
                  <!-- 姓名与角色同名时（如管理员本人）不重复写两遍 -->
                  <span v-if="roleLabel(currentUser.role) !== currentUser.name" class="sider-user-role">
                    {{ roleLabel(currentUser.role) }}
                  </span>
                </span>
              </div>
              <div class="sider-actions">
                <div class="sider-help">
                  <button type="button" class="help-link" @click="helpOpen = true">
                    <svg
                      viewBox="0 0 16 16"
                      width="14"
                      height="14"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="1.5"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      aria-hidden="true"
                    >
                      <circle cx="8" cy="8" r="6" />
                      <path d="M8 7.4v3.4" />
                      <path d="M8 4.8v.2" />
                    </svg>
                    用法说明
                  </button>
                </div>
                <button
                  type="button"
                  class="sider-link sider-theme"
                  :aria-label="themeButtonLabel"
                  :title="themeButtonLabel"
                  @click="cycleTheme"
                >
                  <!-- 三种状态三种图标：深色=满月，亮色=太阳，跟随系统=半圆。
                       只留图标不写文字：侧栏底部一行要放「用法说明 / 主题 / 退出登录」
                       三个操作，写上文字会把「退出登录」挤到换行（实测过）。
                       主题状态放在 title 与 aria-label 里，鼠标悬停能看到。 -->
                  <svg
                    v-if="currentTheme === 'dark'"
                    viewBox="0 0 16 16"
                    width="14"
                    height="14"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M13.5 9.6A5.6 5.6 0 0 1 6.4 2.5a5.6 5.6 0 1 0 7.1 7.1Z" />
                  </svg>
                  <svg
                    v-else-if="currentTheme === 'light'"
                    viewBox="0 0 16 16"
                    width="14"
                    height="14"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <circle cx="8" cy="8" r="3.1" />
                    <path d="M8 1.6v1.3M8 13.1v1.3M1.6 8h1.3M13.1 8h1.3" />
                    <path d="m3.5 3.5.9.9M11.6 11.6l.9.9M12.5 3.5l-.9.9M4.4 11.6l-.9.9" />
                  </svg>
                  <svg
                    v-else
                    viewBox="0 0 16 16"
                    width="14"
                    height="14"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <circle cx="8" cy="8" r="5.4" />
                    <path d="M8 2.6a5.4 5.4 0 0 0 0 10.8Z" fill="currentColor" stroke="none" />
                  </svg>
                </button>
                <button
                  type="button"
                  class="sider-link sider-logout"
                  :disabled="loggingOut"
                  @click="logout"
                >
                  <svg
                    viewBox="0 0 16 16"
                    width="14"
                    height="14"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M6.5 2.5H4.2A1.2 1.2 0 0 0 3 3.7v8.6a1.2 1.2 0 0 0 1.2 1.2h2.3" />
                    <path d="M10.5 5.2 13 8l-2.5 2.8" />
                    <path d="M13 8H6.5" />
                  </svg>
                  {{ loggingOut ? '退出中…' : '退出登录' }}
                </button>
              </div>
            </div>
          </n-layout-sider>
          <n-layout-content
            data-scroll-container
            class="app-content"
            content-style="padding: 0; overflow: auto"
          >
            <!-- 窄屏顶栏：侧栏收进抽屉，这里保留品牌与菜单开关 -->
            <div v-if="!isPublic" class="mobile-bar">
              <div class="brand brand--mobile">
                <img class="brand-mark" src="/favicon.svg" alt="" width="24" height="24" />
                <span class="brand-name">you.zi</span>
              </div>
              <button
                type="button"
                class="mobile-menu-btn"
                :aria-expanded="mobileNavOpen"
                aria-controls="app-sider"
                :aria-label="mobileNavOpen ? '关闭导航菜单' : '打开导航菜单'"
                @click="mobileNavOpen = !mobileNavOpen"
              >
                <svg
                  viewBox="0 0 16 16"
                  width="18"
                  height="18"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.5"
                  stroke-linecap="round"
                  aria-hidden="true"
                >
                  <path v-if="!mobileNavOpen" d="M3 4.5h10M3 8h10M3 11.5h10" />
                  <path v-else d="m4 4 8 8M12 4l-8 8" />
                </svg>
              </button>
            </div>
            <div
              v-if="mobileNavOpen"
              class="sider-scrim"
              aria-hidden="true"
              @click="mobileNavOpen = false"
            ></div>
            <!-- aria-labelledby 指向各视图的页面标题（id="page-title"）：
                 路由切换后焦点被移到这里，读屏要能报出「这是哪一页」，
                 光有一个空的 <main> 是没有名字的。 -->
            <main
              id="main-content"
              data-main
              tabindex="-1"
              class="main-content"
              :class="{
                'main-content--public': isPublic,
                'main-content--board': route.path === '/board',
              }"
              aria-labelledby="page-title"
            >
              <router-view />
            </main>
          </n-layout-content>
        </n-layout>
        <HelpModal v-model:show="helpOpen" />
        <OnboardingTour />
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup>
/**
 * 主导航：两组。
 *   业务 —— 看板 / 项目
 *   管理 —— 度量 / 通知(我自己的) / 人员(管理员) / 空间(管理员) / 设置
 *
 * 2026-12-24：删掉「验收轮次」与「改记录」两个侧栏入口。
 *   - 验收轮次的入口在项目详情里（项目 → 概览 → 验收轮次），侧栏再列一遍
 *     只是重复；
 *   - 改记录是管理员对单条工单的纠错动作，它长在工单详情弹窗里，
 *     不该再有一张全站列表页（那张页和看板是同一批工单）。
 */
import { computed, defineComponent, h, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMessage, useDialog } from 'naive-ui'
import { zhCN, dateZhCN } from 'naive-ui'
import { bindFeedback, notify } from './feedback.js'
import { currentUser, clearUser } from './auth.js'
import api from './api/index.js'
import { buildThemeOverrides } from './planeTheme.js'
import {
  applyStoredTheme,
  resolveTheme,
  setTheme,
  storedTheme,
  systemPrefersDark,
  watchSystemTheme,
  THEME_DARK,
  THEME_LIGHT,
  THEME_SYSTEM,
} from './theme.js'
import HelpModal from './components/HelpModal.vue'
import OnboardingTour from './components/OnboardingTour.vue'
import { dismissOnboarding, maybeAutoStartOnboarding } from './onboarding.js'
import { ROLE_LABELS } from './terms.js'
import { canSeeMenu } from './menuMatrix.js'

const route = useRoute()
const router = useRouter()

/** 侧栏导航的线性图标（16px，currentColor 描边，不引入图标库） */
const NAV_PATHS = {
  board: ['M2.5 3.2h11v9.6h-11z', 'M6.2 3.2v9.6', 'M9.8 3.2v9.6'],
  projects: [
    'M2.8 4.6A1.8 1.8 0 0 1 4.6 2.8h2.1l1.3 1.6h3.4a1.8 1.8 0 0 1 1.8 1.8v4.2a1.8 1.8 0 0 1-1.8 1.8H4.6a1.8 1.8 0 0 1-1.8-1.8z',
  ],
  acceptance: [
    'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2z',
    'm5.4 8.1 1.8 1.8 3.4-3.7',
  ],
  followups: [
    'M3 3.6h2.4v8.8H3z',
    'M6.8 3.6h2.4v6H6.8z',
    'M10.6 3.6H13v3.8h-2.4z',
  ],
  metrics: ['M3 13V8.4', 'M8 13V3.6', 'M13 13V6.6'],
  notifications: [
    'M8 2.4a3.5 3.5 0 0 0-3.5 3.5c0 2.9-1.1 3.7-1.1 3.7h9.2s-1.1-.8-1.1-3.7A3.5 3.5 0 0 0 8 2.4z',
    'M6.7 12.1a1.4 1.4 0 0 0 2.6 0',
  ],
  users: [
    'M8 7.5a2.3 2.3 0 1 0 0-4.6 2.3 2.3 0 0 0 0 4.6z',
    'M3.3 13.2c.4-2.3 2.2-3.6 4.7-3.6s4.3 1.3 4.7 3.6',
  ],
  spaces: [
    'M2.6 5.2a1 1 0 0 1 1-1h2.2l1.2 1.4h5.4a1 1 0 0 1 1 1v5.8a1 1 0 0 1-1 1H3.6a1 1 0 0 1-1-1z',
  ],
  defects: [
    'M5.2 5.8h5.6v4.4a2.8 2.8 0 0 1-5.6 0z',
    'M5.2 7.6H3.4',
    'M10.8 7.6h1.8',
    'M5.6 5.2 4.4 4',
    'M10.4 5.2 11.6 4',
    'M5.8 10.4 4.8 11.6',
    'M10.2 10.4l1 1.2',
    'M8 3.4v2.4',
  ],
  settings: [
    'M3 4.8h10',
    'M3 11.2h10',
    'M5.6 3.5a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6z',
    'M10.4 9.9a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6z',
  ],
}

function navIcon(name) {
  const paths = NAV_PATHS[name] || NAV_PATHS.projects
  return h(
    'svg',
    {
      viewBox: '0 0 16 16',
      width: 16,
      height: 16,
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': 1.5,
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
      'aria-hidden': 'true',
    },
    paths.map((d) => h('path', { d }))
  )
}

/** 角色短名：侧栏用户名旁边的身份标记 */
function roleLabel(role) {
  return ROLE_LABELS[role] || role || ''
}

const userInitial = computed(() => String(currentUser.value?.name || '').trim().charAt(0) || '·')

/** 退出登录：吊销服务端会话、清本地态、回登录页 */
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

/** 口径说明弹窗（统一帮助入口；侧栏底部按钮打开） */
const helpOpen = ref(false)

/**
 * 主题：把 design token 灌进 naive-ui 组件。
 *
 * 必须用 computed 而不是启动时算一次的值：深色模式换了 CSS 变量后，
 * naive-ui 的组件（按钮、输入框、菜单、弹窗）还拿着启动时的亮色值，
 * 于是深色下有一半控件是亮底黑字。themeVersion 一变就重算。
 */
const themeVersion = ref(0)
const themeOverrides = computed(() => {
  // 读一下 themeVersion 建立依赖：它的值不参与计算，只用来触发重算。
  void themeVersion.value
  return buildThemeOverrides()
})

/** 取消系统主题订阅（组件卸载时调） */
let stopSystemWatch = null

/** 当前实际主题（'light' / 'dark'）—— 只用于给切换按钮选图标与文案 */
const currentTheme = ref(resolveTheme())

/**
 * 切换主题。
 *
 * 三态循环：跟随系统 → 亮色 → 深色 → 跟随系统。
 *
 * 为什么不是二元开关：'system' 这一档是「不锁死」的意思，
 * 系统切了界面跟着切。把它塞进一个 on/off 开关里，用户就再也
 * 表达不出「我想跟系统走」这个偏好了。
 */
function cycleTheme() {
  const order = [THEME_SYSTEM, THEME_LIGHT, THEME_DARK]
  const cur = storedTheme()
  const next = order[(order.indexOf(cur) + 1) % order.length]
  currentTheme.value = setTheme(next)
  themeVersion.value++
  notify.info(
    next === THEME_SYSTEM
      ? '主题：跟随系统'
      : next === THEME_LIGHT
        ? '主题：亮色'
        : '主题：深色',
  )
}

/**
 * 主题切换按钮的无障碍名与悬浮提示。
 *
 * 按钮只留图标（侧栏底部一行放三个操作，写上文字会把「退出登录」挤到换行），
 * 所以当前状态与「点击后会变成什么」都靠 title / aria-label 说明。
 * 读屏用户靠 aria-label，鼠标用户靠 title。
 */
const themeButtonLabel = computed(() => {
  const cur = storedTheme()
  const next = cur === THEME_SYSTEM ? '亮色' : cur === THEME_LIGHT ? '深色' : '跟随系统'
  const state =
    cur === THEME_SYSTEM
      ? `当前跟随系统（${systemPrefersDark() ? '深色' : '亮色'}）`
      : `当前${cur === THEME_LIGHT ? '亮色' : '深色'}`
  return `主题：${state}，点击切换到${next}`
})

/** 系统主题变了：只有偏好是「跟随系统」时才跟着变 */
onMounted(() => {
  applyStoredTheme()
  currentTheme.value = resolveTheme()
  themeVersion.value++
  stopSystemWatch = watchSystemTheme((theme) => {
    currentTheme.value = theme
    themeVersion.value++
  })
})

onUnmounted(() => {
  stopSystemWatch?.()
})

/** 登录页等公开页面：不画侧边导航 */
const isPublic = computed(() => Boolean(route.meta?.public))
/** 自带通栏页头与内边距的页面（看板 / 空间）：不再套 main 的 32px 外框 */
const isFlushPage = computed(() => route.path === '/board')

const menuOptions = computed(() => {
  // 菜单可见性是产品口径，不是权限实现：矩阵在 menuMatrix.js 里，
  // 后端的服务层还会再判一次（前端隐藏只是少一个入口，不是门禁）。
  //
  // 分组不变（业务 / 管理），但每个角色能看到哪几项按角色矩阵走：
  //   研发   看板 项目 缺陷 设置 通知
  //   测试   项目 缺陷 验收 设置 通知
  //   产品   项目 缺陷 验收 设置 通知 空间 度量
  //   管理员 全部
  //
  // 「看板」是干活入口（工单都在这儿流转），「项目」是管理入口（建项目、
  // 看项目台账、进项目详情）。中间删过一次「项目」，理由是它和看板里的
  // 范围下拉重复 —— 结果是「新建项目」完全找不到地方进（用户反馈）。
  // 所以两项都留：分工不同，看板管工单，项目管项目本身的资料与立项。
  const role = currentUser.value?.role
  const isAdmin = Boolean(currentUser.value?.is_admin) || role === 'admin'
  const see = (path) => canSeeMenu(role, path, isAdmin)

  const business = []
  if (see('/board')) {
    business.push({ label: '看板', key: '/board', icon: () => navIcon('board') })
  }
  if (see('/projects')) {
    business.push({ label: '项目', key: '/projects', icon: () => navIcon('projects') })
  }
  // 「验收」只有测试、产品与管理员看得到：后端 assert_can_verdict 只放这三人，
  // 研发看到入口点下去必然 403，不如不露。
  if (see('/acceptance')) {
    business.push({ label: '验收', key: '/acceptance', icon: () => navIcon('acceptance') })
  }
  if (see('/defects')) {
    business.push({ label: '缺陷', key: '/defects', icon: () => navIcon('defects') })
  }

  const manage = []
  if (see('/metrics')) {
    manage.push({ label: '度量', key: '/metrics', icon: () => navIcon('metrics') })
  }
  if (see('/notifications')) {
    manage.push({ label: '通知', key: '/notifications', icon: () => navIcon('notifications') })
  }
  // 人员 / 空间是管理员专属：其他人连菜单入口都不该看到。
  // 管理员不再只看 role='admin'：任何角色成员都可以被设为管理员
  // （users.is_admin，后端 /api/auth/me 给的 is_admin 已经合过 role）。
  if (see('/users')) {
    manage.push({ label: '人员', key: '/users', icon: () => navIcon('users') })
  }
  if (see('/spaces')) {
    manage.push({ label: '空间', key: '/spaces', icon: () => navIcon('spaces') })
  }
  if (see('/settings')) {
    manage.push({ label: '设置', key: '/settings', icon: () => navIcon('settings') })
  }
  return [
    { type: 'group', key: 'group-business', label: '业务', children: business },
    { type: 'group', key: 'group-manage', label: '管理', children: manage },
  ]
})

const activeKey = computed(() => {
  const p = route.path
  if (p.startsWith('/board')) return '/board'
  // 项目列表与项目详情（概览 / 需求文档 / 验收轮次）都归「项目」
  if (p.startsWith('/projects')) return '/projects'
  if (p.startsWith('/defects')) return '/defects'
  if (p.startsWith('/acceptance')) return '/acceptance'
  if (p.startsWith('/metrics')) return '/metrics'
  if (p.startsWith('/notifications')) return '/notifications'
  if (p.startsWith('/users')) return '/users'
  if (p.startsWith('/spaces')) return '/spaces'
  if (p.startsWith('/settings')) return '/settings'
  // catch-all 404：不高亮任何一项
  return undefined
})

/**
 * 侧栏菜单键盘可达：naive-ui 的菜单项是 div，不进入浏览器 Tab 顺序。
 * 给每个菜单项补 tabindex=0 / role=link / aria-label，并支持 Enter/Space 激活、
 * ↑/↓ 在菜单项之间移动（WAI 菜单的键盘预期）。
 */
function syncMenuA11y() {
  document.querySelectorAll('.app-menu .n-menu-item-content').forEach((el) => {
    el.setAttribute('tabindex', '0')
    el.setAttribute('role', 'link')
    const label = (el.querySelector('.n-menu-item-content-header')?.textContent || el.textContent || '').trim()
    if (label) el.setAttribute('aria-label', `前往${label}`)
    if (el.classList.contains('n-menu-item-content--selected')) {
      el.setAttribute('aria-current', 'page')
    } else {
      el.removeAttribute('aria-current')
    }
  })
}

/**
 * naive-ui 的 n-select 把 aria-label 挂在外层 div，真正可聚焦的
 * `.n-base-selection-label` 是无名 div。把名称/角色补到实际焦点元素上，
 * 读屏才会把 7 个筛选项播报成具名 combobox。
 */
let selectLabelSeq = 0
function syncSelectA11y() {
  document.querySelectorAll('.n-select[aria-label]').forEach((root) => {
    const label = root.getAttribute('aria-label')
    const inner = root.querySelector('.n-base-selection-label')
    if (!inner || !label) return
    inner.setAttribute('role', 'combobox')
    inner.setAttribute('aria-haspopup', 'listbox')
    // 不给 inner 再写一份 aria-label：外层 n-select 已有 aria-label，
    // 测试与读屏查询都以它为根；重复会让 [aria-label="..."] 命中两个元素。
    // 用 aria-labelledby 指向隐藏标签，既保留根节点属性，又让焦点元素有名字。
    let id = root.dataset.a11yLabelId
    if (!id) {
      id = `pm-select-label-${++selectLabelSeq}`
      root.dataset.a11yLabelId = id
    }
    let lab = document.getElementById(id)
    if (!lab) {
      lab = document.createElement('span')
      lab.id = id
      lab.className = 'sr-only'
      lab.textContent = label
      root.parentElement?.insertBefore(lab, root)
    } else if (lab.textContent !== label) {
      lab.textContent = label
    }
    inner.setAttribute('aria-labelledby', id)
    // 隐藏标签放进 root 内部（position:absolute 对 flex 父容器不占位）：
    // 原来插在 root 前面当兄弟节点，把 flex 筛选条里的每个下拉挤开缝隙。
    if (lab.parentElement !== root) root.appendChild(lab)
    // 内层 <input class="n-base-selection-input"> 也补上可访问名（读屏聚焦时用得上）
    const input = root.querySelector('input.n-base-selection-input')
    if (input && !input.getAttribute('aria-label')) input.setAttribute('aria-label', label)
  })
}

/**
 * naive-ui 的 n-input 把 aria-label 挂在外层 div 上，真正的 <input> 是无名的。
 * 给没有 id（也就没有 label[for]）也没有自带 aria-label 的内层 input 补上可访问名。
 */
function syncInputA11y() {
  document.querySelectorAll('.n-input[aria-label]').forEach((root) => {
    const label = root.getAttribute('aria-label')
    if (!label) return
    const inner = root.querySelector('input.n-input__input-el, textarea.n-input__textarea-el')
    if (!inner) return
    if (inner.id || inner.getAttribute('aria-label') || inner.getAttribute('aria-labelledby')) return
    inner.setAttribute('aria-label', label)
  })
}

let a11yRaf = 0
function scheduleA11y() {
  if (a11yRaf) return
  a11yRaf = requestAnimationFrame(() => {
    a11yRaf = 0
    syncMenuA11y()
    syncSelectA11y()
    syncInputA11y()
  })
}
function onMenuKeydown(e) {
  const el = e.target?.closest?.('.n-menu-item-content')
  if (!el) return
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    el.click()
    return
  }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    const items = [...document.querySelectorAll('.app-menu .n-menu-item-content')]
    const idx = items.indexOf(el)
    if (!items.length) return
    const next =
      e.key === 'ArrowDown'
        ? items[(idx + 1) % items.length]
        : items[(idx - 1 + items.length) % items.length]
    next?.focus()
  }
}
watch(menuOptions, () => nextTick(syncMenuA11y), { flush: 'post' })
watch(activeKey, () => nextTick(syncMenuA11y), { flush: 'post' })

/** 窄屏导航抽屉（桌面端始终展开，不受此状态影响） */
const mobileNavOpen = ref(false)
/** 新手引导的自动弹出定时器 */
let onboardingTimer = 0
function onGlobalKeydown(e) {
  if (e.key === 'Escape') mobileNavOpen.value = false
}
let a11yObserver = null
onMounted(() => {
  window.addEventListener('keydown', onGlobalKeydown)
  nextTick(scheduleA11y)
  // 页面/弹窗异步渲染出新控件时补同步（只监听子节点增删，属性写入不会触发自身）
  a11yObserver = new MutationObserver(scheduleA11y)
  a11yObserver.observe(document.body, { childList: true, subtree: true })
})
onUnmounted(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
  a11yObserver?.disconnect()
  if (a11yRaf) cancelAnimationFrame(a11yRaf)
  clearTimeout(onboardingTimer)
})

/**
 * 新手引导：登录后进业务页时，按「设置 → 新手引导」的开关与是否看过决定弹不弹。
 * 等半秒再弹，让首屏标题和导航先渲染出来 —— 引导要指着它们讲，
 * 弹的时候页面还是空白就只剩一张居中的卡片了。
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
watch(() => route.path, () => {
  mobileNavOpen.value = false
  nextTick(scheduleA11y)
})

function onMenu(key) {
  mobileNavOpen.value = false
  router.push(key)
}

function focusMain() {
  const main = document.querySelector('main[data-main]')
  if (!main) return
  main.classList.add('main-content--kbd')
  main.focus()
}

/** 在 provider 之内挂一次，把 message/dialog 句柄交给非组件代码用 */
const FeedbackBridge = defineComponent({
  name: 'FeedbackBridge',
  setup() {
    bindFeedback({ message: useMessage(), dialog: useDialog() })
    return () => null
  },
})

// 路由切换后把标题改成「页面名 · you.zi 研发过程管理」，用户和读屏都能确认自己在哪
watch(
  () => route.meta?.title,
  (title) => {
    const base = 'you.zi 研发过程管理'
    document.title = title ? `${title} · ${base}` : base
  },
  { immediate: true }
)
</script>

<style>
.app-layout {
  height: 100vh;
  background: var(--pm-surface-base);
}

/* 侧栏是 chrome 层（不是数据表面），所以允许玻璃与光：
 * 底色半透明 + 模糊，内容区滚动的卡片会从它背后透过去一点。
 * 表格/列表/看板列不这么做 —— 背后有几百行字的表面必须不透明。 */
.app-sider {
  position: relative;
  background: var(--pm-glass-bg);
  border-right-color: var(--pm-line) !important;
  box-shadow: 1px 0 0 var(--pm-line);
  -webkit-backdrop-filter: blur(var(--pm-glass-blur)) saturate(1.4);
  backdrop-filter: blur(var(--pm-glass-blur)) saturate(1.4);
}

/* 侧栏顶部一束品牌光：交代「光源在上」，把视线引到品牌与第一组导航 */
.app-sider::before {
  content: '';
  position: absolute;
  inset: 0 0 auto 0;
  height: 240px;
  pointer-events: none;
  background: radial-gradient(
    260px 180px at 20% 0%,
    var(--pm-glow-accent),
    transparent 70%
  );
}

.app-sider .n-layout-sider-scroll-container {
  height: 100%;
  position: relative;
  z-index: 1;
}

/* 品牌区：52px 顶栏，28px 图标 + 两行字 */
.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  height: 52px;
  padding: 0 14px;
  border-bottom: 1px solid var(--pm-line-subtle);
}
.brand-mark {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  flex: none;
  /* 品牌标记加一圈淡底，把它从侧栏底色里「拎」出来 */
  box-shadow: var(--pm-shadow-raised);
}
.brand-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.15;
}
.brand-name {
  font-size: var(--pm-text-title);
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--pm-ink);
}
.brand-sub {
  margin-top: 2px;
  font-size: var(--pm-text-micro);
  color: var(--pm-ink-ghost);
  white-space: nowrap;
}

/* 菜单：32px 行、13px 字、6px 圆角。
 * 选中态是淡蓝底 + 主墨色 + 左侧 2px 强调色竖条。 */
.app-menu {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 8px 0 12px;
}
.app-sider .n-menu-item-group-title {
  padding: 14px 12px 4px;
  height: auto;
  font-size: var(--pm-text-micro);
  font-weight: 500;
  line-height: 1.4;
  letter-spacing: 0.06em;
  color: var(--pm-ink-ghost);
}
.app-sider .n-menu-item {
  height: 32px;
  margin: 1px 8px;
}
.app-sider .n-menu-item-content {
  height: 100%;
  padding-left: 8px;
  padding-right: 8px;
  border-radius: var(--pm-radius);
  font-size: var(--pm-text-sm);
  font-weight: 500;
  transition: background-color var(--pm-dur) var(--pm-ease),
    color var(--pm-dur) var(--pm-ease);
}
.app-sider .n-menu-item-content::before {
  left: 0;
  right: 0;
  top: 0;
  bottom: 0;
  border-radius: var(--pm-radius);
}
.app-sider .n-menu-item-content--selected::before {
  background: var(--pm-nav-active-bg);
}
/* 选中项左侧一道 2px 强调色竖条：淡蓝底在整屏里不够显眼，
 * 加这道竖条后侧栏的当前位置一眼可见（不占横向空间）。 */
.app-sider .n-menu-item-content--selected::after {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 2px;
  height: 14px;
  border-radius: 0 2px 2px 0;
  background: var(--pm-accent);
}
.app-sider .n-menu-item-content:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: -2px;
}
.app-sider .n-menu-item-content__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  /* 图标跟着文字的墨色走：原来用 ink-ghost（最淡档），
     在浅色画布上几乎看不见。改成 ink-faint，与次要标签同档。 */
  color: var(--pm-ink-faint);
  opacity: 1;
}
.app-sider .n-menu-item-content--selected .n-menu-item-content__icon {
  color: var(--pm-accent);
}
.app-sider .n-menu-item-content-header {
  font-weight: 500;
}

/* 侧栏底部：无框身份行 + 一行等宽次级操作（口径说明 / 退出登录）。
 * 之前是「白色描边卡片里塞头像+退出文字，下面再单挂一行帮助链接」——
 * 框里套框、两行不一致。现在身份直接落在侧栏底，操作收进同一行 ghost 按钮。 */
.sider-foot {
  margin-top: auto;
  padding: 8px 10px 10px;
  border-top: 1px solid var(--pm-line-soft);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.sider-user {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 6px;
  min-width: 0;
  font-size: var(--pm-text-sm);
  line-height: 1.35;
}
.sider-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  flex: none;
  display: grid;
  place-items: center;
  background: var(--pm-accent-subtle);
  border: 1px solid var(--pm-accent-soft);
  color: var(--pm-accent-on-tint);
  font-size: var(--pm-text-micro);
  font-weight: 600;
}
.sider-user-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.3;
}
.sider-user-name {
  font-size: var(--pm-text-sm);
  font-weight: 500;
  color: var(--pm-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sider-user-role {
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-micro);
}
/* 侧栏底部操作行：「用法说明」在左，主题图标与「退出登录」在右。
 *
 * 三个操作挤一行时，文字会换行（「退出登录」被压成两行竖排）。
 * 原因是三个 flex 子项各自按内容宽度撑开，超出侧栏宽度就换行。
 * 修法：给带文字的按钮加 white-space: nowrap（不许折行），
 * 并让主题按钮只占图标宽度；超宽时靠 flex-shrink 压缩留白而不是折行。 */
.sider-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  min-width: 0;
}
.sider-help {
  padding: 0;
  min-width: 0;
}
.help-link,
.sider-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 6px;
  background: none;
  border: 0;
  border-radius: var(--pm-radius);
  font: inherit;
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-ghost);
  cursor: pointer;
  /* 不许折行：折行会把「退出登录」压成竖排两行 */
  white-space: nowrap;
  flex: none;
  transition: background-color var(--pm-dur) var(--pm-ease),
    color var(--pm-dur) var(--pm-ease);
}
/* 主题按钮只有图标，宽度收紧一点 */
.sider-theme {
  padding: 0 5px;
}
.help-link:hover,
.sider-link:hover {
  background: var(--pm-layer);
  color: var(--pm-ink);
}
.sider-link:disabled {
  opacity: 0.5;
  cursor: default;
}
.help-link:focus-visible,
.sider-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}

/* 主内容区：页面地 + 统一留白 */
.app-content {
  background: var(--pm-surface-base);
}
.main-content {
  box-sizing: border-box;
  max-width: 1480px;
  margin: 0 auto;
  padding: var(--pm-gap-24) var(--pm-gap-32) var(--pm-gap-40);
  outline: none;
}
/* 页面入场只淡入不位移（keyframes 在 primitives.css）：
 * 父元素一旦有非 none 的 transform，内部所有 position:sticky
 * （看板页头、吸顶工具栏）都会相对这个动画容器而不是滚动区吸顶。 */
.main-content > * {
  animation: pm-page-in 180ms var(--pm-ease) both;
}
/* 看板 / 空间页：自带通栏页头与内边距，不套 main 的 32px 外框 */
.main-content.main-content--flush {
  max-width: none;
  padding: 0;
}
.main-content--kbd:focus {
  outline: 2px solid var(--pm-accent);
  outline-offset: -2px;
}
/* 登录页：主容器不留内边距，登录页自己控制留白 */
.main-content--public {
  padding: 0;
}
/* 看板工作台：自己管贴边吸顶头与内容内边距，外层不再留一圈灰框与最大宽 1480 限制 */
.main-content--board {
  max-width: none;
  padding: 0;
}
/* 看板页不在根节点加位移动画：transform 会让内部 position:sticky 相对动画层定位而失效 */
.main-content--board {
  animation: none !important;
}

/* 说明文字：caption 档（12px），颜色 --pm-ink-ghost（实测 rgb(101,106,109)） */
.note {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  margin-bottom: var(--pm-gap-8);
}

/* 窄屏顶栏与抽屉：桌面隐藏 */
.mobile-bar {
  display: none;
}
.sider-scrim {
  display: none;
}
.sider-close {
  display: none;
}

@media (max-width: 900px) {
  .mobile-bar {
    position: sticky;
    top: 0;
    z-index: 45;
    display: flex;
    align-items: center;
    justify-content: space-between;
    height: 56px;
    padding: 0 var(--pm-gap-16);
    background: var(--pm-ground);
    border-bottom: 1px solid var(--pm-line);
  }
  .brand--mobile {
    padding: 0;
    gap: 8px;
    height: auto;
    border-bottom: 0;
  }
  .brand--mobile .brand-mark {
    width: 24px;
    height: 24px;
    border-radius: 6px;
  }
  .brand--mobile .brand-name {
    font-size: var(--pm-text-title);
  }
  .sider-close {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    margin-left: auto;
    border: 0;
    border-radius: var(--pm-radius-lg);
    background: none;
    color: var(--pm-ink-soft);
    cursor: pointer;
  }
  .sider-close:hover {
    background: var(--pm-layer);
    color: var(--pm-ink);
  }
  .sider-close:focus-visible {
    outline: 2px solid var(--pm-accent);
    outline-offset: 2px;
  }
  .mobile-menu-btn {
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    margin-right: -8px;
    border: 0;
    border-radius: var(--pm-radius-lg);
    background: none;
    color: var(--pm-ink-soft);
    cursor: pointer;
  }
  .mobile-menu-btn:hover {
    background: var(--pm-layer);
    color: var(--pm-ink);
  }
  .mobile-menu-btn:focus-visible {
    outline: 2px solid var(--pm-accent);
    outline-offset: 2px;
  }
  .app-sider {
    position: fixed !important;
    top: 0;
    left: 0;
    bottom: 0;
    height: 100vh;
    z-index: 60;
    transform: translateX(-100%);
    visibility: hidden;
    transition: transform var(--pm-dur-slow) var(--pm-ease),
      visibility 0s linear var(--pm-dur-slow);
    box-shadow: var(--pm-shadow-popover);
  }
  .app-sider--open {
    transform: translateX(0);
    visibility: visible;
    transition: transform var(--pm-dur-slow) var(--pm-ease), visibility 0s;
  }
  .sider-scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 55;
    background: var(--pm-overlay);
  }
  .main-content {
    padding: var(--pm-gap-20) var(--pm-gap-16) var(--pm-gap-32);
  }
  .main-content.main-content--flush {
    padding: 0;
  }
}
</style>
