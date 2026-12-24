/**
 * 角色与菜单可见性矩阵。
 *
 * 2026-12-24 角色改造：没有「负责人（PM）」这个角色了，
 * 只有四个 —— 研发（dev）/ 测试（qa）/ 产品（product）/ 管理员（admin）。
 *
 * 为什么单独一个模块：
 *   菜单可见性是**产品口径**，不是权限实现。权限实现在后端
 *   （services/permissions.py），这里只回答「这个角色看得到哪些入口」。
 *   两者分开是因为它们的变化节奏不同：后端权限跟着流程走，
 *   菜单跟着「这个人每天要干什么」走。
 *
 * 矩阵（用户口径）：
 *   研发   看板 项目 缺陷 设置 通知
 *   测试   项目 缺陷 验收 设置 通知
 *   产品   项目 缺陷 验收 设置 通知 空间 度量
 *   管理员 全部
 */

/** 角色代码 → 界面上说给人听的说法。 */
export const ROLE_LABELS = {
  dev: '研发',
  qa: '测试',
  product: '产品',
  admin: '管理员',
}

/** 角色代码 → 人话；未知角色回退到原值（不猜）。 */
export function roleName(role) {
  return ROLE_LABELS[role] || role
}

/**
 * 每个角色看得到的菜单项（key 是路由 path）。
 *
 * 顺序不影响功能，但影响读起来顺不顺 —— 按「干活 → 验收 → 管理」排。
 */
export const MENU_BY_ROLE = {
  dev: ['/board', '/projects', '/defects', '/settings', '/notifications'],
  qa: ['/projects', '/defects', '/acceptance', '/settings', '/notifications'],
  product: [
    '/projects',
    '/defects',
    '/acceptance',
    '/settings',
    '/notifications',
    '/spaces',
    '/metrics',
  ],
  admin: [
    '/board',
    '/projects',
    '/defects',
    '/acceptance',
    '/metrics',
    '/notifications',
    '/users',
    '/spaces',
    '/settings',
  ],
}

/**
 * 管理员标记额外解锁的入口。
 *
 * 为什么要单独一份名单：管理员标记（users.is_admin）给的是
 * **「管人、管空间、纠错」**，不是流程里的位置（判结论、提交验收、
 * 团队层指标都是角色能力）。所以标记只能加这两个入口 ——
 * 加多了会出现「菜单看得见，点进去必定 403」。
 */
const ADMIN_FLAG_PATHS = ['/users', '/spaces']

/**
 * 这个角色能不能看到某个入口。
 *
 * role='admin'（管理员这个角色）看得到全部。
 * 管理员标记只额外解锁「人员」「空间」两个入口 —— 理由见 ADMIN_FLAG_PATHS。
 *
 * 为什么不能把标记当万能钥匙：后端 can_verdict / can_view_team_metrics
 * 只看 role，被设为管理员的研发判不了结论、看不了团队指标。
 * 前端给他全部菜单 = 给他一堆必然 403 的入口。
 */
export function canSeeMenu(role, path, isAdmin = false) {
  if (role === 'admin') return true
  const list = MENU_BY_ROLE[role]
  if (!list) return false
  if (list.includes(path)) return true
  return Boolean(isAdmin) && ADMIN_FLAG_PATHS.includes(path)
}

/**
 * 「团队」度量页签：只有产品和管理员看得到。
 *
 * 个人层只出事实、不出比率；比率只在团队层出（docs/01 5.3）。
 *
 * 管理员标记**不解锁**这个页签：团队层指标是产品这个角色的能力，
 * 后端 can_view_team_metrics 只看 role。前端多给一个页签 = 必然 403。
 */
export function canSeeTeamMetrics(role, isAdmin = false) {
  if (role === 'admin') return true
  return role === 'product'
}

/**
 * 空间：产品只读可见，管理员能管。
 *
 * 产品看得到空间列表（有哪些空间、里面有哪些项目），
 * 但加人删空间这些写操作仍然只有管理员能做 —— 后端也这么判。
 *
 * 管理员标记**能**解锁空间（标记给的就是「管空间」）：
 * 后端 POST /api/spaces 的门禁是 assert_is_admin（含标记），
 * 所以读也必须认标记 —— 否则会出现「能建不能看」的自相矛盾。
 */
export function canSeeSpaces(role, isAdmin = false) {
  if (role === 'admin') return true
  if (isAdmin) return true
  return role === 'product'
}
