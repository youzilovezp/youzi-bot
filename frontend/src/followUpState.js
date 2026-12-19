/**
 * 快速跟进工单的状态机（前端唯一一份）。
 *
 * 之前这张表写了两遍：FollowUps.vue 里一份（看板拖拽 + 菜单），
 * ProjectDetail.vue 里又一份（表格按钮），两边很容易走偏 ——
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
 * 真正的命令调用。非法转移在这里就被挡住。
 * @param {string} from 当前状态
 * @param {string} to 目标状态
 * @param {object} api api 客户端
 * @param {string} id 工单 id
 */
export async function runTransition(from, to, api, id) {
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
      return api.verifyFollowUp(id, { passed: false })
    default:
      throw new Error(`未知的转移类型：${kind}`)
  }
}
