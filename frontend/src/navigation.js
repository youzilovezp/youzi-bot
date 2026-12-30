/**
 * 侧栏导航的定义：两项分组 + 图标 + 当前项。
 *
 * 2026-12-30 从 App.vue 抽出来（那个文件已经 1134 行）。
 *
 * 可见性矩阵在 menuMatrix.js —— 这里只管「有哪些入口、长什么样、顺序如何」。
 * 前端隐藏只是少一个入口，真正的门禁在后端。
 *
 * 顺序是**产品契约**（回归断言过）：业务组 看板/项目/验收/缺陷，
 * 管理组 度量/通知/人员/空间/设置。
 */
import {
  BarChart3,
  Bell,
  Bug,
  Folder,
  Kanban,
  Layers,
  LucideSettings,
  LucideShieldCheck,
  LucideUsers,
} from '@lucide/vue'

/** 入口定义：path 是路由也是 key，label 是界面上说的话 */
const ENTRIES = {
  '/board': { label: '看板', icon: Kanban, group: 'business' },
  '/projects': { label: '项目', icon: Folder, group: 'business' },
  '/acceptance': { label: '验收', icon: LucideShieldCheck, group: 'business' },
  '/defects': { label: '缺陷', icon: Bug, group: 'business' },
  '/metrics': { label: '度量', icon: BarChart3, group: 'manage' },
  '/notifications': { label: '通知', icon: Bell, group: 'manage' },
  '/users': { label: '人员', icon: LucideUsers, group: 'manage' },
  '/spaces': { label: '空间', icon: Layers, group: 'manage' },
  '/settings': { label: '设置', icon: LucideSettings, group: 'manage' },
}

/** 两组的标题与顺序（顺序被回归断言锁死） */
export const NAV_GROUPS = [
  { key: 'business', label: '业务', paths: ['/board', '/projects', '/acceptance', '/defects'] },
  { key: 'manage', label: '管理', paths: ['/metrics', '/notifications', '/users', '/spaces', '/settings'] },
]

/**
 * 某个角色看得到的导航。
 *
 * @param {(path: string) => boolean} see 可见性判据（传 canSeeMenu 的偏应用）
 * @returns {{ key: string, label: string, items: { path: string, label: string, icon: object }[] }[]}
 */
export function navGroupsFor(see) {
  return NAV_GROUPS.map((g) => ({
    key: g.key,
    label: g.label,
    items: g.paths
      .filter((p) => see(p))
      .map((p) => ({ path: p, label: ENTRIES[p].label, icon: ENTRIES[p].icon })),
  })).filter((g) => g.items.length > 0)
}

/**
 * 当前路由高亮哪一项。
 *
 * catch-all（404）与登录页返回 undefined —— 侧栏不高亮任何一项
 * （回归断言「未知路由时选中项计数为 0」）。
 */
export function activeNavPath(path) {
  if (path.startsWith('/board')) return '/board'
  // 项目列表与项目详情都归「项目」
  if (path.startsWith('/projects')) return '/projects'
  for (const p of ['/defects', '/acceptance', '/metrics', '/notifications', '/users', '/spaces', '/settings']) {
    if (path.startsWith(p)) return p
  }
  return undefined
}
