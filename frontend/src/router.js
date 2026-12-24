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
  { path: '/', redirect: '/board' },
  {
    path: '/board',
    component: () => import('./views/Board.vue'),
    meta: { title: '看板' },
  },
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
    path: '/defects',
    component: () => import('./views/Defects.vue'),
    meta: { title: '缺陷' },
  },
  {
    // 「验收轮次」页：验收人 / lead 的工作台（判通过、判打回）。
    // 2026-12-23 曾整体移除，但后端命令、状态机、审计与冻结指标口径都在，
    // 导致「研发提交验收 → 验收人判结论」这条原始需求只剩 API 没有界面。
    // 2026-12-24 恢复：它是原始需求 3（验收与打回）的落地界面。
    path: '/acceptance',
    component: () => import('./views/Acceptance.vue'),
    meta: { title: '验收' },
  },
  // 工单页已并进「看板」工作台：老链接与书签（含 ?view=table&q=…）继续可用，
  // query 原样带过去，不丢筛选与视图。
  {
    path: '/follow-ups',
    redirect: (to) => ({ path: '/board', query: to.query }),
  },
  { path: '/metrics', component: () => import('./views/Metrics.vue'), meta: { title: '度量' } },
  {
    path: '/personal/:userId?',
    component: () => import('./views/PersonalFacts.vue'),
    meta: { title: '个人记录' },
  },
  {
    // 「改记录」没有独立页（2026-12-24）：它读的就是看板那批工单，
    // 纠错动作长在工单详情弹窗里。老链接回看板。
    path: '/corrections',
    redirect: '/board',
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
    // 空间（复刻板栗看板的「我的团队」）：仅管理员可见。
    // 路由本身不拦，页面里按 is_admin 显示「只有管理员能看」——
    // 和 /users 一致，真正的门禁在后端（/api/spaces 只放管理员）。
    path: '/spaces',
    component: () => import('./views/Spaces.vue'),
    meta: { title: '空间' },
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
 *
 * 存的是**锚点**（元素 + 它在视口里的偏移），不是裸像素：
 * 只存 scrollTop 的话，内容在视口上方变高时，浏览器为保持视口内容
 * 不动会把 scrollTop 同步抬高（实测 240 → 268，正好是上方内容增长的
 * 28px）。这时数字变了但用户看到的仍是同一批内容 —— 位置其实是对的。
 * 反过来，返回时按裸像素还原，一旦新视图的内容高度不同，指到的地方就
 * 偏了（实测 scrollTop 都回到 240，视口顶行却从「阶段是自动算出来的」
 * 变成「高优先级问题没关」）。锚点还原不受内容高度影响。
 */
function saveScroll(key) {
  const el = scrollContainer()
  if (!el) return
  const map = readPositions()
  map[key] = { top: el.scrollTop, anchor: anchorOf(el) }
  writePositions(map)
}

/**
 * 视口顶部那条内容的锚点：元素在滚动容器内的偏移 + 它自己的标识。
 *
 * 标识用「元素在容器里的序号 + 它的文字」双保险：
 * 元素序号（它在容器里的第几个子节点）能认出同一条内容，
 * 文字在内容重排后仍然对得上。两者都拿不到就返回 null（退回像素还原）。
 */
function anchorOf(el) {
  const box = el.getBoundingClientRect()
  let best = null
  let bestDelta = Infinity
  for (const node of el.querySelectorAll('*')) {
    if (node.children.length) continue // 只看叶子节点
    const r = node.getBoundingClientRect()
    if (!r.height || !r.width) continue
    const delta = r.top - box.top
    // 视口顶部之上一点点：容器的 top 就是视口顶，取最接近的那条
    if (delta > -4 && delta < bestDelta) {
      bestDelta = delta
      best = node
    }
  }
  if (!best) return null
  let index = 0
  let cur = best
  while (cur && cur !== el) {
    cur = cur.previousElementSibling
    index += 1
  }
  return {
    index,
    text: (best.textContent || '').trim().slice(0, 60),
    offset: Math.round(bestDelta),
  }
}

/**
 * 按锚点还原：找到内容相同的那条元素，把它的位置放回视口顶部。
 *
 * 找不到锚点就返回 false，让调用方**继续等**（内容还没渲染完），
 * 超时后才退回像素还原。
 *
 * 关键：找不到时**不能**退回「第一个叶子节点」—— 那是页面顶部，
 * 等于把用户丢回开头，比位置不完美更糟。
 *
 * 还有一种「找到了但没到位」：内容还在加载，容器此刻不够高，
 * 要滚到的位置超出了当前可滚范围，浏览器会把 scrollTop **截断**到最大值。
 * 实测：项目页内容分两批到，第一批渲染完 scrollHeight 只有 499（可视 420，
 * 最大只能滚到 79），但锚点要还原到 266 —— 写进去被截成 79，
 * 页面随后长高到 859，位置却停在那儿，用户看到的是另一条内容。
 * 所以写完要核对：**没落到想去的位置**就是还没到位，返回 false 让调用方继续等。
 */
function restoreByAnchor(el, anchor, savedTop) {
  if (!anchor) {
    el.scrollTop = savedTop
    return true
  }
  const box = el.getBoundingClientRect()
  const leaves = [...el.querySelectorAll('*')].filter((n) => {
    if (n.children.length) return false
    const r = n.getBoundingClientRect()
    return r.height > 0 && r.width > 0
  })
  if (!leaves.length) return false // 内容还没渲染出来
  const byText = leaves.filter(
    (n) => (n.textContent || '').trim().slice(0, 60) === anchor.text,
  )
  if (!byText.length) return false // 这条内容还没出现（可能数据还没到）
  // 按序号挑最接近的那个：内容重排过的时候序号比文字更可靠
  const target =
    byText.find((n) => siblingIndex(n, el) === anchor.index) || byText[0]
  const delta = target.getBoundingClientRect().top - box.top
  const want = el.scrollTop + delta - (anchor.offset || 0)
  const max = el.scrollHeight - el.clientHeight
  const clamped = Math.max(0, Math.min(want, Math.max(max, 0)))
  el.scrollTop = clamped
  // 想去的位置超出了当前能滚的范围 → 内容还没长够，等下一帧。
  // 这里不返回 true：截断值不是用户要的位置，等内容到齐了再写。
  if (Math.abs(clamped - want) > 1) return false
  return true
}

/** 元素在容器里的序号（第几个子节点），用于认出「同一条内容」。 */
function siblingIndex(node, container) {
  let index = 0
  let cur = node
  while (cur && cur !== container) {
    cur = cur.previousElementSibling
    index += 1
  }
  return index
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
    //
    // 存的是 {top, anchor}：老版本只存裸数字，这里也认。
    const raw = readPositions()[to.fullPath]
    const saved =
      typeof raw === 'number'
        ? { top: raw, anchor: null }
        : { top: raw?.top ?? 0, anchor: raw?.anchor ?? null }
    const target = saved.top
    const deadline = Date.now() + 3000
    const tryRestore = () => {
      if (target === 0 && !saved.anchor) {
        el.scrollTop = 0
        return
      }
      // 锚点还原优先：找到同一条内容，把它放回视口顶。
      // 锚点找不到 = 内容还没渲染出来（数据还在路上）→ 继续等，
      // 别急着退回像素 —— 像素还原在内容高度不同的时候会指错地方
      // （实测 scrollTop 回到 240，视口顶行却从「阶段是自动算出来的」
      //  变成「高优先级问题没关」）。
      if (saved.anchor) {
        if (restoreByAnchor(el, saved.anchor, target)) return
        if (Date.now() > deadline) {
          // 等够了还没还原到位：内容真的变了，或者一直不够高。
          // 最后再试一次锚点（这时内容可能刚好长齐了），
          // 还不行就退回像素（尽力而为）。
          if (restoreByAnchor(el, saved.anchor, target)) return
          const max = el.scrollHeight - el.clientHeight
          el.scrollTop = Math.min(target, Math.max(max, 0))
          return
        }
        requestAnimationFrame(tryRestore)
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
