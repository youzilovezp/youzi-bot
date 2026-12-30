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

/** 内容滚动容器：新外壳里 `[data-scroll-container]` 本身就是带 overflow:auto
 *  的那个（`.yz-shell__scroll`）。2026-12-30 之前是 naive-ui 的
 *  `n-layout-content` + 内层 `.n-layout-scroll-container`。 */
function scrollContainer() {
  return document.querySelector('[data-scroll-container]')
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
 * 标识用「**同文字元素里的第几个** + 它的文字」双保险：
 * 文字在内容重排后仍然对得上；第几个能认出同一条内容。
 *
 * 为什么不用「元素在容器里的第几个子节点」：那个序号对**同父的兄弟**才有区分力。
 * 表格里每个验收轮次都有一个叫「判打回」的操作按钮（实测一页 11 个），
 * 它们各自的「第几个兄弟」都是 1 —— 用它匹配会永远选中第一个，
 * 还原到完全不同的位置（实测 top 526 → 停在 246）。
 * 「同文字元素里的第几个」才有区分力：一个页面上文字相同的元素通常不多，
 * 正序数一遍就能唯一认出。
 */
function anchorOf(el) {
  const box = el.getBoundingClientRect()
  let best = null
  let bestDelta = Infinity
  for (const node of visibleLeaves(el)) {
    const r = node.getBoundingClientRect()
    const delta = r.top - box.top
    // 视口顶部之上一点点：容器的 top 就是视口顶，取最接近的那条
    if (delta > -4 && delta < bestDelta) {
      bestDelta = delta
      best = node
    }
  }
  if (!best) return null
  const text = (best.textContent || '').trim().slice(0, 60)
  return {
    index: ordinalAmongSameText(el, best, text),
    text,
    offset: Math.round(bestDelta),
    // 锚点在容器里的**文档绝对位置**（scrollTop + 离顶偏移）。
    // 序号是「认出是哪一个」，绝对位置是「它当时在哪」——
    // 两个都记，还原时才能互相校验：
    // 序号认出的元素位置与这里差太远，说明认错了（内容重排过），
    // 那就退回绝对位置，而不是把用户放到一个陌生的地方。
    absPos: Math.round(el.scrollTop + bestDelta),
  }
}

/**
 * 容器里「可见的叶子元素」—— 存锚点和还原锚点必须用**同一套**定义，
 * 否则序号会错位：某个元素在一处算进去了、在另一处被滤掉，
 * 「同文字里的第几个」就指向了别的元素（实测还原到了完全不同的内容）。
 */
function visibleLeaves(container) {
  const out = []
  for (const n of container.querySelectorAll('*')) {
    if (n.children.length) continue // 只看叶子节点
    const r = n.getBoundingClientRect()
    if (!r.height || !r.width) continue
    out.push(n)
  }
  return out
}

/**
 * 元素在「同文字叶子元素」里的正序序号（第几个，从 0 起）。
 *
 * 找不到同文字的（理论上不会，因为 best 自己就符合）时返回 0。
 */
function ordinalAmongSameText(container, node, text) {
  const same = visibleLeaves(container).filter(
    (n) => (n.textContent || '').trim().slice(0, 60) === text,
  )
  const i = same.indexOf(node)
  return i < 0 ? 0 : i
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
  // 与 anchorOf 用同一个 visibleLeaves：两边的叶子集合必须一致，
  // 否则「同文字里的第几个」会指向别的元素。
  const leaves = visibleLeaves(el)
  if (!leaves.length) return false // 内容还没渲染出来
  const byText = leaves.filter(
    (n) => (n.textContent || '').trim().slice(0, 60) === anchor.text,
  )
  if (!byText.length) return false // 这条内容还没出现（可能数据还没到）

  // 两种认法，互相校验：
  //   序号 —— 「同文字元素里的第几个」，认出是**哪一条**内容；
  //   绝对位置 —— 它当时在文档的哪个位置。
  // 两者差太远说明认错了（内容重排过、同文字元素多了少了），
  // 这时用绝对位置：位置可能差一点，但至少是同一片区域，
  // 比落到一个陌生内容上强。
  const target = byText[anchor.index] ?? byText[0]
  const delta = target.getBoundingClientRect().top - box.top
  let want = el.scrollTop + delta - (anchor.offset || 0)
  if (anchor.absPos != null) {
    const absWant = anchor.absPos - (anchor.offset || 0)
    // 差超过一屏（说明认出的根本不是那条内容）就用绝对位置。
    if (Math.abs(want - absWant) > el.clientHeight) {
      want = absWant
    }
  }
  const max = el.scrollHeight - el.clientHeight
  const clamped = Math.max(0, Math.min(want, Math.max(max, 0)))
  el.scrollTop = clamped
  // 想去的位置超出了当前能滚的范围 → 内容还没长够，等下一帧。
  // 这里不返回 true：截断值不是用户要的位置，等内容到齐了再写。
  if (Math.abs(clamped - want) > 1) return false
  return true
}

/**
 * 离开前记下当前位置（to 是详情、from 是列表时，记的是列表的位置）
 */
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
//
// **还原必须等路由过渡结束**（见 restoreScrollNow 的调用方）：
// 过渡期间新旧两页同时在场，退场页 absolute 化脱离文档流 —— 容器里
// 装的是「半截页面」，锚点元素要么找不到、要么位置是错的，
// 还原会锁在一个错的位置上（实测 top 526 → 停在 252）。
/**
 * 本次导航待还原的滚动位置（还没有执行）。
 *
 * 存在模块作用域里：afterEach 只记录「还原到哪个视图」，
 * 真正写 scrollTop 的时机由 App.vue 的路由过渡结束钩子决定 ——
 * 过渡期间页面结构是「半成品」，这时候算锚点必然算错。
 */
let pendingRestore = null

router.afterEach((to, from) => {
  // 记住「这次要还原到哪里」，等过渡结束再执行。
  //
  // 同 path 不同 query（切筛选、切 tab）**也要还原**：
  // fullPath 设计的本意就是「同一个 path 下的不同 query 是不同的视图」，
  // 各自记各自的位置。不还原的话，切完筛选位置还留在旧视图上，
  // 下一个视图的位置就被覆盖了（实测 plain 的 20 被 query 的 60 盖掉）。
  //
  // 但同 path 时组件不重挂 → 没有路由过渡 → after-enter 不会触发，
  // 所以这里立即执行还原。
  if (from.path === to.path) {
    pendingRestore = to.fullPath
    restoreScrollNow()
  } else {
    pendingRestore = to.fullPath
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

/**
 * 执行待还原的滚动位置。由 App.vue 在路由过渡结束后调用。
 *
 * 没有待还原的导航（比如首屏直接进来）时什么都不做。
 */
export function restoreScrollNow() {
  if (!pendingRestore) return
  const key = pendingRestore
  pendingRestore = null

  const el = scrollContainer()
  if (!el) return

  // 键是 fullPath：/projects 与 /projects?stage=验收中 是两个视图，
  // 各自记各自的位置。同一个视图回来时还原它自己的位置；
  // 从没访问过的视图没有记录，就是 0（从顶部开始）。
  //
  // 存的是 {top, anchor}：老版本只存裸数字，这里也认。
  const raw = readPositions()[key]
  const saved =
    typeof raw === 'number'
      ? { top: raw, anchor: null }
      : { top: raw?.top ?? 0, anchor: raw?.anchor ?? null }
  const target = saved.top
  const deadline = Date.now() + 3000

  // **先等内容稳定再算位置**：页面的首屏数据是异步的，数据到之前
  // 锚点元素虽然已经在 DOM 里（或者有个同名的别的东西在），但它离顶的
  // 距离还不是最终值 —— 这时候写 scrollTop 会锁定在一个错的位置上，
  // 而且 restoreByAnchor 会认为「写成功了」就返回（实测 top 526 → 停在 246）。
  // 判据：容器高度连续两帧不变才算内容到齐。
  let lastHeight = -1
  let stableFrames = 0

  const tryRestore = () => {
    const height = el.scrollHeight
    if (height === lastHeight) {
      stableFrames += 1
    } else {
      stableFrames = 0
      lastHeight = height
    }
    // 至少连续两帧高度不变才动。内容本来就没高度变化（短页面）时，
    // 第一帧就会满足。
    if (stableFrames < 1 && Date.now() < deadline) {
      requestAnimationFrame(tryRestore)
      return
    }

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

export default router
