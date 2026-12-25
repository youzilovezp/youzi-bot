/**
 * 日期/数值显示。
 *
 * 期望值都用「本地构造的 Date → toISOString」得到，所以断言与运行机器的时区无关：
 * 格式化读的是本地分量，绕一圈还是同一个本地时刻。
 */
import { describe, expect, test } from 'vitest'

import {
  formatDate,
  formatDateCompact,
  formatDateTime,
  formatDays,
  formatNumber,
  formatPercent,
} from '../src/utils/format.js'

const local = (y, m, d, h = 0, min = 0) => new Date(y, m - 1, d, h, min).toISOString()

describe('formatDateTime', () => {
  test('ISO 串显示成本地「年-月-日 时:分」，不带时区偏移', () => {
    expect(formatDateTime(local(2026, 12, 20, 9, 2))).toBe('2026-12-20 09:02')
    expect(formatDateTime(local(2026, 1, 5, 0, 0))).toBe('2026-01-05 00:00')
  })

  test('空值显示「—」，非法值原样显示（不显示 Invalid Date）', () => {
    expect(formatDateTime(null)).toBe('—')
    expect(formatDateTime(undefined)).toBe('—')
    expect(formatDateTime('')).toBe('—')
    expect(formatDateTime('待补')).toBe('待补')
  })
})

describe('formatDate / formatDateCompact', () => {
  test('date 字段（本来就只有日期）原样显示，不因时区偏一天', () => {
    expect(formatDate('2026-12-20')).toBe('2026-12-20')
    expect(formatDateCompact('2026-12-20')).toBe('12-20')
    expect(formatDateCompact('2026-01-05')).toBe('01-05')
  })

  test('带时间的值按本地日期取，不做 UTC 解释', () => {
    expect(formatDate(local(2026, 12, 20, 23, 30))).toBe('2026-12-20')
    expect(formatDateCompact(local(2026, 12, 20, 23, 30))).toBe('12-20')
  })

  test('空值与非法值', () => {
    expect(formatDate(null)).toBe('—')
    expect(formatDate('')).toBe('—')
    expect(formatDate('下季度')).toBe('下季度')
    expect(formatDateCompact(null)).toBe('—')
    expect(formatDateCompact('下季度')).toBe('下季度')
  })
})

describe('比率与数值', () => {
  test('0 是真值：必须显示 0.0%，不能掉进空值分支', () => {
    expect(formatPercent(0)).toBe('0.0%')
    expect(formatNumber(0)).toBe('0.0')
    expect(formatDays(0)).toBe('0.0 天')
  })

  test('正常值按固定小数位显示', () => {
    expect(formatPercent(0.5)).toBe('50.0%')
    expect(formatPercent(1)).toBe('100.0%')
    expect(formatNumber(3.14159)).toBe('3.1')
    expect(formatNumber(3.14159, 0)).toBe('3')
    expect(formatNumber(3.14159, 2)).toBe('3.14')
    expect(formatDays(2.5)).toBe('2.5 天')
  })

  test('空值 / NaN 显示「—」，不显示 NaN%', () => {
    for (const f of [formatPercent, formatNumber, formatDays]) {
      expect(f(null)).toBe('—')
      expect(f(undefined)).toBe('—')
      expect(f(NaN)).toBe('—')
    }
  })
})
