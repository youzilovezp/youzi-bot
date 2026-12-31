/**
 * 新手引导的流程内容。
 *
 * 为什么单独一个模块：引导的文案要跟着业务模型走，而业务模型跟着
 * `docs/01-solution-v2.md` 与 `docs/11-caliber-v1.md` 走。把它从组件里
 * 拆出来，改文案不必碰组件，也便于单测直接断言内容。
 *
 * 引导的定位：**讲协作流程**，不是讲「哪里有什么按钮」。
 * 旧版那 5 步（左边是导航 / 这里是当前页面 / 有不懂随时查）读完
 * 用户还是不知道一件事怎么流转、自己在里面干什么 —— 那是帮助文档的活。
 *
 * 四步的分工：
 *   1. 全局模型：一张图把「项目 → 需求 → 指派 → 验收 → 工单 → 度量」串起来
 *   2. 工单流转：一条工单从待处理到已关闭，谁在每一步做什么
 *   3. 你的角色：按当前登录者的角色给任务清单（不同角色看到的内容不同）
 *   4. 去哪干：把这些活对应到侧栏入口
 *
 * 内容来源：角色分工见 `docs/01-solution-v2.md` §1.1，验收轮次与工单流转
 * 见同文 §1.4，指标口径见 `docs/11-caliber-v1.md`。
 */

import { MENU_BY_ROLE } from './menuMatrix.js'
import { navGroupsFor } from './navigation.js'

/** 全局模型：六个环节，按真实先后顺序 */
export const FLOW_STAGES = [
  {
    id: 'project',
    label: '项目',
    role: '管理员',
    detail: '管理员建项目；项目成员维护需求文档与里程碑',
  },
  {
    id: 'assign',
    label: '指派研发',
    role: '管理员',
    detail: '把项目指给具体研发',
  },
  {
    id: 'round',
    label: '验收轮次',
    role: '研发 → 验收人',
    detail: '研发提交验收，验收人（测试或产品）判通过或打回',
  },
  {
    id: 'followup',
    label: '快速跟进',
    role: '全员',
    detail: '日常问题在看板上流转，有专人负责',
  },
  {
    id: 'defect',
    label: '缺陷',
    role: '全员',
    detail: '登记缺陷，挂在某条需求下',
  },
  {
    id: 'metrics',
    label: '度量',
    role: '产品 / 管理员',
    detail: '从上面的记录算出来，不手工填',
  },
]

/** 一条工单的四态流转 */
export const FOLLOW_UP_FLOW = [
  {
    status: '待处理',
    owner: '研发',
    action: '刚被指派，还没动',
    note: '在看板第一列',
  },
  {
    status: '处理中',
    owner: '研发',
    action: '开始处理',
    note: '做完了提交复验',
  },
  {
    status: '待确认',
    owner: '测试',
    action: '提交复验，等人点头',
    note: '不通过就退回「处理中」',
  },
  {
    status: '已关闭',
    owner: '—',
    action: '验收通过，这张单结束',
    note: '终态，不能再改',
  },
]

/**
 * 各角色的「今天该看哪儿、该干什么」。
 *
 * key 是 `menuMatrix.js` 的角色代码（dev / qa / product / admin）。
 * 顺序按「先看什么、再做什么」排，不是按菜单顺序。
 */
// 不导出：只有 roleTask() 用它。外层不需要知道四角色的原始结构。
const ROLE_TASKS = {
  dev: {
    label: '研发',
    summary: '你负责把项目做出来，并把发现的题改完。',
    tasks: [
      { text: '在【看板】处理指派给你的工单', where: '看板' },
      { text: '改完点「提交复验」，交回给测试', where: '看板' },
      { text: '做完了在项目里「提交验收」，发起一轮验收', where: '项目' },
      { text: '自己发现的问题登记成【缺陷】', where: '缺陷' },
    ],
    note: '看板只显示跟你有关的那部分 —— 别人的单子不用管。',
    entries: ['/board', '/projects', '/defects'],
  },
  qa: {
    label: '测试',
    summary: '你负责给验收下结论，并把不合格的问题登记清楚。',
    tasks: [
      { text: '在【验收】页判「通过」或「打回」', where: '验收' },
      { text: '判打回时一次登记这版的所有问题', where: '验收' },
      { text: '给每个问题写明该谁负责、多严重', where: '验收' },
      { text: '复验研发修好的工单，通过就关掉', where: '验收' },
    ],
    note: '打回时一次登记完，别拆成好几轮 —— 轮次越多数据越难看。',
    entries: ['/acceptance', '/projects', '/defects'],
  },
  product: {
    label: '产品',
    summary: '你负责把项目台账和需求维护好，并盯住整体进度。',
    tasks: [
      { text: '维护所管项目的台账：挂需求文档、排里程碑', where: '项目' },
      { text: '记进展与阻塞，卡住了让相关人知道', where: '项目' },
      { text: '给验收下结论（也可以由测试来判）', where: '验收' },
      { text: '在【度量】看整体效率与返工情况', where: '度量' },
    ],
    note: '建项目和指派研发由管理员做；度量里的数字都是算出来的，改不了。',
    entries: ['/projects', '/acceptance', '/metrics'],
  },
  admin: {
    label: '管理员',
    summary: '你负责管人、管空间，并裁决责任归属上的争议。',
    tasks: [
      { text: '建账号、分配角色', where: '人员' },
      { text: '建空间，把人和项目装进去', where: '空间' },
      { text: '裁决责任归属填错的问题（必须写原因，留痕）', where: '项目' },
      { text: '在【度量】看团队层数据', where: '度量' },
    ],
    note: '责任归属改错会让整套数据失真，所以每一步都留审计。',
    entries: ['/users', '/spaces', '/projects', '/metrics'],
  },
}

/** 侧栏聚光用的目标选择器（跨版本稳定，与 class 名解耦一点） */
export const SIDER_TARGET = '.yz-sider__nav'

/**
 * 按角色给出步骤 3 的内容。未知角色给一个通用版本，不猜。
 */
export function roleTask(role) {
  return (
    ROLE_TASKS[role] || {
      label: '你',
      summary: '这里记着你参与的工单、项目和验收记录。',
      tasks: [
        { text: '在【看板】处理跟你有关的工单', where: '看板' },
        { text: '在【项目】看项目与需求的进展', where: '项目' },
      ],
      note: '不确定该做什么时，看【设置】里的角色说明。',
    }
  )
}

/**
 * 按角色给出步骤 4 要列的侧栏入口。
 *
 * **只列这个角色真正要先用的几个**，不是把整份菜单抄一遍 ——
 * 管理员能看九个入口，全列出来是一屏没人看的字，等于没列。
 * 每个角色在 `ROLE_TASKS.entries` 里声明自己的关键入口。
 *
 * 标签与说明仍然取自真实菜单（`navigation.js` 的分组与标签），
 * 不另维护一份名字；而且**只列该角色真的看得到的** ——
 * 列一个菜单里没有的入口，等于教用户去找一条死路。
 *
 * @param {string} role 角色代码
 * @returns {Array<{ path: string, label: string, note: string }>}
 */
export function entriesFor(role) {
  const visible = MENU_BY_ROLE[role] || []
  const labels = new Map()
  for (const group of navGroupsFor(() => true)) {
    for (const item of group.items) labels.set(item.path, item.label)
  }
  const notes = ENTRY_NOTES
  const wanted = ROLE_TASKS[role]?.entries || visible
  return wanted
    .filter((path) => visible.includes(path) && labels.has(path))
    .map((path) => ({
      path,
      label: labels.get(path),
      note: notes[path] || '',
    }))
}

/** 每个入口一句话说明它在干嘛（只写用户真正需要的那几个） */
const ENTRY_NOTES = {
  '/board': '处理工单',
  '/projects': '看项目与需求台账',
  '/acceptance': '下验收结论',
  '/defects': '登记缺陷',
  '/metrics': '看整体效率',
  '/notifications': '与你有关的提醒',
  '/users': '建号、分配角色',
  '/spaces': '按空间看项目与人员',
  '/settings': '个人偏好与帮助',
}
