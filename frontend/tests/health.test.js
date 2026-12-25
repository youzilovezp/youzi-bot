/**
 * 「停滞」阈值。
 *
 * 界面上写的是「超过 14 天算停滞」，所以 14 天本身不算、15 天算；
 * 后端没给天数（null / 字符串）时不能判成停滞。
 */
import { describe, expect, test } from 'vitest'

import { STALL_DAYS, isStalled } from '../src/utils/health.js'

describe('isStalled', () => {
  test('阈值就是界面上写的 14 天', () => {
    expect(STALL_DAYS).toBe(14)
  })

  test('边界：14 天不算，14.5 / 15 天算', () => {
    expect(isStalled(14)).toBe(false)
    expect(isStalled(14.5)).toBe(true)
    expect(isStalled(15)).toBe(true)
    expect(isStalled(0)).toBe(false)
  })

  test('没有天数或不是数字时不算停滞', () => {
    for (const v of [null, undefined, NaN, '20', {}, [], true]) {
      expect(isStalled(v)).toBe(false)
    }
  })
})
