/**
 * 路由与导航连续性。
 *
 * 滚动位置：内容滚动区在 App.vue 的 n-layout-content（不是 window），
 * 所以 scrollBehavior 拿不到它；这里用路由钩子把「每个 path 上次的 scrollTop」
 * 记在内存里，返回时还原（列表 → 详情 → 返回，具体行还在原位）。
 * 刷新页面后会丢（sessionStorage 里存着最近一次位置，切路由时写）。
 */

import { createRouter, createWebHistory } from 'vue-router'
import { resolveAuth } from './auth.js'

const SCROLL_KEY = 'pmtool_scroll_positions'

function readPositions() {
  try {
    return JSON.parse(sessionStorage.getItem(SCROLL_KEY) || '{}')
  } catch {
    return {}
  }
}

function writePositions(map) {
  try {
    sessionStorage.setItem(SCROLL_KEY, JSON.stringify(map))
  } catch {
    /* 隐私模式 / 配额满：忽略 */
  }
}

const routes = [
  {
    path: '/login',
    component: () => import('./views/Login.vue'),
    meta: { title: '登录', public: true },
  },
  { path: '/', redirect: '/projects' },
  {
    path: '/projects',
    component: () => import('./views/Projects.vue'),
    meta: { title: '项目' },
  },
  {
    path: '/projects/:id',
    component: () => import('./views/ProjectDetail.vue'),
    meta: { title: '项目详情' },
  },
  {
    path: '/acceptance',
    component: () => import('./views/Acceptance.vue'),
    meta: { title: '验收' },
  },
  {
    path: '/follow-ups',
    component: () => import('./views/FollowUps.vue'),
    meta: { title: '快速跟进' },
  },
  { path: '/metrics', component: () => import('./views/Metrics.vue'), meta: { title: '度量' } },
  {
    path: '/corrections',
    component: () => import('./views/Corrections.vue'),
    meta: { title: '纠错' },
  },
  {
    path: '/notifications',
    component: () => import('./views/Notifications.vue'),
    meta: { title: '通知' },
  },
  {
    path: '/users',
    component: () => import('./views/Users.vue'),
    meta: { title: '人员' },
  },
  {
    path: '/settings',
    component: () => import('./views/Settings.vue'),
    meta: { title: '设置' },
  },
]

const router = createRouter({ history: createWebHistory(), routes })

/** 内容滚动容器：n-layout-content 的内层 `.n-layout-scroll-container`
 *  才是真正带 overflow:auto 的那个（data-scroll-container 在它的父元素上）。 */
function scrollContainer() {
  return (
    document.querySelector('[data-scroll-container] .n-layout-scroll-container') ||
    document.querySelector('[data-scroll-container]')
  )
}

function saveScroll(path) {
  const el = scrollContainer()
  if (!el) return
  const map = readPositions()
  map[path] = el.scrollTop
  writePositions(map)
}

// 离开前记下当前位置（to 是详情、from 是列表时，记的是列表的位置）
router.beforeEach(async (to, from) => {
  if (from.path && from.path !== to.path) saveScroll(from.path)

  // 登录守卫：业务页面先问一次 /api/auth/me，未登录送登录页（带上原地址）。
  // 在此之前页面会把 401 当普通接口错误直接画出来（人工复查指出），
  // 既没有登录页，也没给入口，唯一能登录的按钮藏在「设置」里。
  if (to.meta?.public) return true
  const user = await resolveAuth()
  if (user) return true
  if (to.path === '/login') return true
  return { path: '/login', query: { redirect: to.fullPath } }
})

// 进入后还原：子组件的首屏数据是异步的，还原那一刻容器高度可能还是 0
// （滚不动）。所以这里轮询几帧，直到能滚到目标位置或超时。
router.afterEach((to, from) => {
  const el = scrollContainer()
  if (el) {
    const saved = readPositions()[to.path]
    const target = typeof saved === 'number' ? saved : 0
    let tries = 0
    const tryRestore = () => {
      if (target === 0) {
        el.scrollTop = 0
        return
      }
      const max = el.scrollHeight - el.clientHeight
      if (max >= target - 1 || tries++ >= 20) {
        el.scrollTop = Math.min(target, Math.max(max, 0))
        return
      }
      requestAnimationFrame(tryRestore)
    }
    requestAnimationFrame(() => requestAnimationFrame(tryRestore))
  }
  // 焦点管理：路由切换后把焦点移回主内容起点，屏幕阅读器能读到新页面标题。
  //
  // 只在**换了页面**时才做：同一页面改 query（切筛选、切 tab、改日期范围）
  // 不该抢焦点 —— 实测用户在 select 上选筛选条件，焦点会被甩到 MAIN，
  // 键盘用户直接丢了位置（WCAG 2.4.7：焦点落点必须可见可预期）。
  // 判据用 path 是否变化：query 变化不算换页。
  if (from.path && from.path !== to.path) {
    requestAnimationFrame(() => {
      const main = document.querySelector('main[data-main]')
      if (main) main.focus({ preventScroll: true })
    })
  }
})

export default router
