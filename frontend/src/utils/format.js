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

/** 比率显示：空值或分母为 0 时显示 `—`，不显示 `NaN%`。 */
export function formatPercent(v) {
  if (v == null || Number.isNaN(v)) return '—'
  return `${(v * 100).toFixed(1)}%`
}

export function formatNumber(v, digits = 1) {
  if (v == null || Number.isNaN(v)) return '—'
  return Number(v).toFixed(digits)
}
