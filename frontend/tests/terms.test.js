/**
 * 界面用语：严重度提示。
 *
 * P0/P1 本身是内部代号，鼠标停在药丸上要给人话；未知级别不编说法。
 */
import { describe, expect, test } from 'vitest'

import { SEVERITY_HELP, TERMINAL_NOTE, severityHint } from '../src/terms.js'
import { terminalNote } from '../src/followUpState.js'

describe('severityHint', () => {
  test('四级都给出人话', () => {
    expect(severityHint('P0')).toBe('P0：挡着别人干活，必须马上处理')
    expect(severityHint('P1')).toBe('P1：严重，要优先处理')
    expect(severityHint('P2')).toBe('P2：一般')
    expect(severityHint('P3')).toBe('P3：轻微')
  })

  test('大小写与空格不影响判定', () => {
    expect(severityHint('p1')).toBe('P1：严重，要优先处理')
    expect(severityHint('  p0  ')).toBe('P0：挡着别人干活，必须马上处理')
  })

  test('未知级别只回显代号，不编解释', () => {
    expect(severityHint('P9')).toBe('P9')
    expect(severityHint('p9')).toBe('P9')
    expect(severityHint('')).toBe('')
    expect(severityHint(null)).toBe('')
    expect(severityHint(undefined)).toBe('')
  })

  test('总说明覆盖四级', () => {
    for (const level of ['P0', 'P1', 'P2', 'P3']) {
      expect(SEVERITY_HELP).toContain(level)
    }
  })
})

describe('终态说明只有一个说法', () => {
  test('用语表与状态机给同一句（两处各写一遍就会漂）', () => {
    expect(TERMINAL_NOTE).toBe(terminalNote('已关闭'))
    expect(TERMINAL_NOTE).toBe('已结束，不能再改')
  })
})
