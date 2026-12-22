/**
 * 快速跟进工单的状态机（前端唯一一份）。
 *
 * 之前这张表写了两遍：FollowUps.vue 里一份（看板拖拽 + 菜单），
 * ProjectDetail.vue 里又一份（表格按钮），两边很容易走偏，
 * 曾经出现过「处理中」一律映射到 verify(passed=false)，
 * 而服务端只接受「待确认」来源，于是状态机第一步在界面上永远 409。
 *
 * 现在弹窗、表格、看板都从这里取，非法转移只会出现在服务端那侧。
 * 与后端 src/pmtool/state_machines.py 的 FOLLOW_UP_TRANSITIONS 一致。
 */

/** 状态 → 可达状态 → 调哪条命令 */
const TRANSITIONS = {
  待处理: { 处理中: 'start' },
  处理中: { 待确认: 'resolve' },
  待确认: { 已关闭: 'verify-pass', 处理中: 'verify-fail' },
  已关闭: {},
}

/** 状态机的四个状态（看板分列就是它们） */
export const FOLLOW_UP_STATUSES = ['待处理', '处理中', '待确认', '已关闭']

/**
 * 这张工单能去的下一状态。
 *
 * 主操作是「向前推进」的那一步：待处理→开始处理、处理中→提交复验、
 * 待确认→通过。不通过是退回，留在次要位。
 * @param {string} status 当前状态
 * @returns {Array<{label: string, key: string, target: string, tone: string}>}
 */
export function nextTransitions(status) {
  const targets = Object.keys(TRANSITIONS[status] || {})
  return targets.map((target) => ({
    key: `${status}→${target}`,
    target,
    label: transitionLabel(status, target),
    tone: target === '处理中' && status === '待确认' ? 'default' : 'primary',
  }))
}

/** 按钮文案：说清这一步做什么，而不是只说目标状态 */
export function transitionLabel(from, to) {
  if (from === '待处理' && to === '处理中') return '开始处理'
  if (from === '处理中' && to === '待确认') return '提交复验'
  if (from === '待确认' && to === '已关闭') return '通过'
  if (from === '待确认' && to === '处理中') return '不通过'
  return `改为「${to}」`
}

/** 合法转移判定（前端先挡一道，错了直接提示，不发请求） */
export function canTransition(from, to) {
  return Boolean(TRANSITIONS[from]?.[to])
}

/**
 * 终态说明。
 *
 * 终态（已关闭）没有下一步，但界面要说清「为什么没有」——
 * 留一个 disabled 的「改状态…」按钮会让人以为功能坏了，
 * 说一句「已经结束了」才是事实。
 *
 * 为什么要短：看板卡片的动作区只剩约 150px（「撤销」按钮占掉一块），
 * 长句会换行，把卡片撑高，同一屏出现两种高度（实测 158 / 177）。
 * 状态名由旁边的状态 chip 或列头给出，这里不必重复。
 *
 * @param {string} status 当前状态
 * @returns {string} 终态说明文案；非终态返回空串
 */
export function terminalNote(status) {
  if (nextTransitions(status).length) return ''
  return '已结束，不能再改'
}

/**
 * 一张工单在「看板 / 弹窗」两处应该给出的动作。
 *
 * 两处共用这一份，避免各写各的：
 *   - 看板：拖拽为主 + 卡片动作区直出同一组按钮
 *   - 弹窗：直出同一组动作按钮
 * 表格行点开就是详情弹窗，行内只留「撤销」这个审计动作，不再放流转按钮
 * —— 同一个决策给两套入口只会让词表漂移。
 * 语义不一致就是模式错误（用户在一个地方学会的操作，换个地方就不认得了）。
 * 由于每个状态最多只有 1–2 个合法目标，不再保留与直出按钮重复的「改状态…」下拉。
 *
 * @param {object} item 工单对象
 * @returns {{primary: Array, all: Array, terminal: string}}
 *   primary  —— 建议直出成按钮的动作
 *   all     —— 全部合法转移（含 primary），用于下拉菜单
 *   terminal —— 终态说明；非终态是空串
 */
export function actionsFor(item) {
  const all = nextTransitions(item?.status)
  return { primary: all, all, terminal: terminalNote(item?.status) }
}

/**
 * 这个动作是不是「打回」（要写原因、要二次确认的那一下）。
 *
 * 判定只看 tone：主操作是向前推进的一步，tone='default' 就是退回那一步（不通过）。
 * 卡片、弹窗两处都用它，别各写一遍 if (label === '不通过')。
 * @param {{tone?: string}} action
 */
export function isRejectAction(action) {
  return action?.tone === 'default'
}

/**
 * 真正的命令调用。非法转移在这里就被挡住。
 * @param {string} from 当前状态
 * @param {string} to 目标状态
 * @param {object} api api 客户端
 * @param {string} id 工单 id
 * @param {{reason?: string}} [opts] verify-fail（打回）必须带 reason
 */
export async function runTransition(from, to, api, id, opts = {}) {
  const kind = TRANSITIONS[from]?.[to]
  if (!kind) {
    throw new Error(`状态机不支持把「${from}」改成「${to}」`)
  }
  switch (kind) {
    case 'start':
      return api.startFollowUp(id)
    case 'resolve':
      return api.resolveFollowUp(id, {})
    case 'verify-pass':
      return api.verifyFollowUp(id, { passed: true })
    case 'verify-fail':
      // 打回必须写原因：服务端也会拦（CommandError → 400），前端先把理由带上
      return api.verifyFollowUp(id, { passed: false, reason: opts.reason })
    default:
      throw new Error(`未知的转移类型：${kind}`)
  }
}
