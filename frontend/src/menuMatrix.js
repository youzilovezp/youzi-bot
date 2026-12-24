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
 * 这个角色能不能看到某个入口。
 *
 * 管理员走 is_admin 标记（任何角色都能被设为管理员），
 * 所以 admin 之外的角色被设为管理员后，也能看到全部入口。
 */
export function canSeeMenu(role, path, isAdmin = false) {
  if (isAdmin || role === 'admin') return true
  const list = MENU_BY_ROLE[role]
  if (!list) return false
  return list.includes(path)
}

/**
 * 「团队」度量页签：只有产品和管理员看得到。
 *
 * 个人层只出事实、不出比率；比率只在团队层出（docs/01 5.3）。
 */
export function canSeeTeamMetrics(role, isAdmin = false) {
  if (isAdmin || role === 'admin') return true
  return role === 'product'
}

/**
 * 空间：产品只读可见，管理员能管。
 *
 * 产品看得到空间列表（有哪些空间、里面有哪些项目），
 * 但加人删空间这些写操作仍然只有管理员能做 —— 后端也这么判。
 */
export function canSeeSpaces(role, isAdmin = false) {
  if (isAdmin || role === 'admin') return true
  return role === 'product'
}
