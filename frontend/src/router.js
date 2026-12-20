/**
 * 路由与导航连续性。
 *
 * 滚动位置：内容滚动区在 App.vue 的 n-layout-content（不是 window），
 * 所以 scrollBehavior 拿不到它；这里用路由钩子把「每个 fullPath 上次的
 * scrollTop」记在 sessionStorage 里，返回时还原（列表 → 详情 → 返回，
 * 具体行还在原位）。
 *
 * 键是 fullPath 而不是 path：同一个 path 下不同 query 是不同的视图
 * （/projects 与 /projects?stage=验收中 显示两份不同内容），位置不能混。
 * 刷新页面后会丢 —— sessionStorage 只记着最近一次的位置。
 */

import { createRouter, createWebHistory } from 'vue-router'
import { resolveAuth } from './auth.js'

// 键带版本号：旧版按 path 存（不带 query），那些旧键会把同 path
// 不同 query 的位置混在一起。换个键名，旧数据自然作废。
const SCROLL_KEY = 'pmtool_scroll_positions_v2'

/**
 * 最近一次交互是不是键盘：决定换页后 <main> 的焦点环要不要显示。
 *
 * Chrome 在鼠标点击之后再用脚本 focus(tabindex="-1") 也可能命中
 * :focus-visible，于是点侧栏导航时整页边缘会出现一圈蓝色焦点框
 * （用户反馈的「莫名其妙的蓝线」）。这里自己记交互模态：
 * 只有键盘导航才给 main 打 .main-content--kbd，焦点环 CSS 只认这个类；
 * 鼠标导航仍然移动焦点（读屏能读出新页面标题），但不画框。
 */
let keyboardNav = false
if (typeof window !== 'undefined') {
  window.addEventListener('keydown', () => { keyboardNav = true }, true)
  window.addEventListener(
    'pointerdown',
    () => {
      keyboardNav = false
      document.querySelector('main[data-main]')?.classList.remove('main-content--kbd')
    },
    true
  )
}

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
    meta: { title: '验收轮次' },
  },
  {
    path: '/follow-ups',
    component: () => import('./views/FollowUps.vue'),
    meta: { title: '快速跟进工单' },
  },
  { path: '/metrics', component: () => import('./views/Metrics.vue'), meta: { title: '度量' } },
  {
    path: '/personal/:userId?',
    component: () => import('./views/PersonalFacts.vue'),
    meta: { title: '个人事实清单' },
  },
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
  // catch-all：坏链接 / 过期书签要有一个明确的「页面不存在」态。
  // 之前没有兜底路由：router-view 渲染空壳（main 的 innerHTML 是注释占位），
  // document.title 只剩站点名，侧栏还把高亮兜到「设置」——用户不知道发生了什么，
  // 还会被引到一个无关页面（A4）。
  {
    path: '/:pathMatch(.*)*',
    component: () => import('./views/NotFound.vue'),
    meta: { title: '页面不存在' },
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

/**
 * 记下当前滚动位置。
 *
 * 键是 fullPath（含 query），不是 path：
 * 同一个 path 下不同 query 是不同的视图 —— /projects 与
 * /projects?stage=验收中 显示的是两份内容，位置不能混。
 * 之前用 path 做键，用户在 /projects 滚到 800px，改成
 * /projects?stage=验收中（path 没变），afterEach 会把那个
 * 800px 盖到新视图上，而新视图可能只有 3 行。
 */
function saveScroll(key) {
  const el = scrollContainer()
  if (!el) return
  const map = readPositions()
  map[key] = el.scrollTop
  writePositions(map)
}

// 离开前记下当前位置（to 是详情、from 是列表时，记的是列表的位置）
router.beforeEach(async (to, from) => {
  // 换 query 也算换了视图：筛选换了就该记新位置。
  // 但 from 在首次导航时是空的，那时不记。
  if (from.fullPath) saveScroll(from.fullPath)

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
// （滚不动）。所以这里轮询到能滚到目标位置为止。
//
// 预算用**时间**而不是帧数：帧数在负载高时会被拖长 ——
// 20 帧在后台繁忙时可能只有几百毫秒，数据还没到就放弃了，
// 滚动位置就永远停在 0（实测整套回归跑到这一步时偶尔失败，
// 单独跑必过）。3 秒够了：接口慢也不会超过这个量级。
router.afterEach((to, from) => {
  const el = scrollContainer()
  if (el) {
    // 键是 fullPath：/projects 与 /projects?stage=验收中 是两个视图，
    // 各自记各自的位置。同一个视图回来时还原它自己的位置；
    // 从没访问过的视图没有记录，就是 0（从顶部开始）。
    const saved = readPositions()[to.fullPath]
    const target = typeof saved === 'number' ? saved : 0
    const deadline = Date.now() + 3000
    const tryRestore = () => {
      if (target === 0) {
        el.scrollTop = 0
        return
      }
      const max = el.scrollHeight - el.clientHeight
      if (max >= target - 1) {
        el.scrollTop = Math.min(target, Math.max(max, 0))
        return
      }
      if (Date.now() > deadline) {
        // 内容始终没到那么高（数据变少了）：滚到能滚的最远处
        el.scrollTop = Math.max(max, 0)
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
    const showRing = keyboardNav
    requestAnimationFrame(() => {
      const main = document.querySelector('main[data-main]')
      if (!main) return
      main.classList.toggle('main-content--kbd', showRing)
      main.focus({ preventScroll: true })
    })
  }
})

export default router
