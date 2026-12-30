/**
 * 工单事件 → 一句看得懂的话。
 *
 * 抽出来是因为两处都要读同一份 payload：
 *   - 详情弹窗的时间线（把事件渲染成句子）；
 *   - 详情弹窗的「能不能改记录」判据（看有没有 supersedes 链）。
 * 两处各解析一遍 JSON 迟早会走偏。
 */
import { formatDateTime } from '../../utils/format.js'

/** 解析事件 payload（JSON 文本），拿不到就返回 null。 */
export function eventPayload(ev) {
  if (!ev?.payload) return null
  if (typeof ev.payload === 'object') return ev.payload
  try {
    const v = JSON.parse(ev.payload)
    return v && typeof v === 'object' ? v : null
  } catch {
    return null
  }
}

const EVENT_FIELD_LABELS = {
  responsibility: '责任归属',
  severity: '严重度',
  resolved_at: '修复时间',
  verified_at: '验收通过时间',
  origin_assignment_id: '来源接手',
}

/** 修改记录里每个字段的新值展示成人话 */
function eventFieldValue(key, value) {
  if (key === 'origin_assignment_id') return '已更新'
  if (key === 'resolved_at' || key === 'verified_at') {
    return value ? formatDateTime(value) : '未填写'
  }
  return `「${value ?? '—'}」`
}

/**
 * 一条事件 → 一句看得懂的话。
 * 服务端的 type 是内部叫法（状态转移 / 纠错等），这里翻成用户读得懂的动作，
 * 并把 payload 里的字段变化、原因展开；拿不到细节时退回类型名，不编造。
 */
export function eventView(ev) {
  const p = eventPayload(ev) || {}
  const type = ev?.type || ''

  if (type === '状态转移') {
    if (!p.from && p.to) {
      return {
        title: '新建工单',
        detail: p.to !== '待处理' ? `初始状态：${p.to}` : '',
      }
    }
    if (p.from && p.to) {
      return { title: `状态从「${p.from}」改为「${p.to}」`, detail: '' }
    }
    return { title: '状态变更', detail: '' }
  }

  if (type === '复验不通过') {
    const to = p.to ? `，退回「${p.to}」` : ''
    return {
      title: `复验不通过${to}`,
      detail: p.reason ? `原因：${p.reason}` : '',
    }
  }

  if (type === '撤销') {
    const move = p.from && p.to ? `：从「${p.from}」退回「${p.to}」` : ''
    const who = p.undone_actor ? `撤销了 ${p.undone_actor} 的操作` : ''
    const why = p.reason ? `原因：${p.reason}` : ''
    return {
      title: `撤销${move}`,
      detail: [who, why].filter(Boolean).join('；'),
    }
  }

  if (type === '纠错') {
    const fields =
      p.corrected_fields && typeof p.corrected_fields === 'object'
        ? Object.entries(p.corrected_fields).map(
            ([key, value]) =>
              `${EVENT_FIELD_LABELS[key] || key}改为${eventFieldValue(key, value)}`
          )
        : []
    return {
      title: fields.length ? `修改记录：${fields.join('，')}` : '修改记录',
      detail: p.reason ? `原因：${p.reason}` : '',
    }
  }

  return {
    title: type || '事件',
    detail: typeof p.reason === 'string' ? `原因：${p.reason}` : '',
  }
}
