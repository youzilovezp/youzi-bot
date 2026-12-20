/**
 * 日期/数值显示的单一入口。
 *
 * 之前的问题：表格里 submitted_at / updated_at / planned_at 直接输出 ISO 字符串
 * （`2026-12-18T09:02:13.446+00:00`，一行看不完还带时区偏移），
 * 只有进展流水一处做了本地化，同一个时间在两个页面的读法不一样。
 */

const pad = (n) => String(n).padStart(2, '0')

/** 本地时间 `YYYY-MM-DD HH:mm`。空值与非法值统一显示 `—`。 */
export function formatDateTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** 只到日期 `YYYY-MM-DD`（planned_at 这类 date 字段本来就只有日期）。 */
export function formatDate(value) {
  if (!value) return '—'
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return String(value)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/**
 * 紧凑日期 `25 Oct` —— 看板卡片用。
 *
 * 与画布签名件同形态（`15 Apr, 2025` 里省掉日号前导零、
 * 月份用缩写）。省下的不只是字符：看板列窄（1280px 下每列 244px，
 * 卡片内容只有 202px），`2026-10-25` 完整日期放不进第一行，
 * 整张卡就多出一行高度。
 */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function formatDateCompact(value) {
  if (!value) return '—'
  let d
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, day] = value.split('-').map(Number)
    d = new Date(y, m - 1, day)
  } else {
    d = new Date(value)
  }
  if (Number.isNaN(d.getTime())) return String(value)
  return `${d.getDate()} ${MONTHS[d.getMonth()]}`
}

/** 比率显示：空值或分母为 0 时显示 `—`，不显示 `NaN%`。 */
export function formatPercent(v) {
  if (v == null || Number.isNaN(v)) return '—'
  return `${(v * 100).toFixed(1)}%`
}

export function formatNumber(v, digits = 1) {
  if (v == null || Number.isNaN(v)) return '—'
  return Number(v).toFixed(digits)
}

/** 时长（天）：保留 1 位小数，空值显示 `—`。修复时长 / 返工周期用。 */
export function formatDays(v) {
  if (v == null || Number.isNaN(v)) return '—'
  return `${Number(v).toFixed(1)} 天`
}
