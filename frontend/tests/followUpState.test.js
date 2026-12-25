/**
 * 工单状态机（前端唯一一份）。
 *
 * 期望表抄自后端 src/pmtool/state_machines.py 的 FOLLOW_UP_TRANSITIONS：
 * 前端这张表漂移过，代价是「处理中」在界面上永远 409（见模块头注释）。
 * 所以这里穷举 4×4 组合钉死，不抽查。
 */
import { describe, expect, test, vi } from 'vitest'

import {
  FOLLOW_UP_STATUSES,
  actionsFor,
  canTransition,
  isRejectAction,
  nextTransitions,
  runTransition,
  terminalNote,
  transitionLabel,
} from '../src/followUpState.js'

/** 后端口径：每个状态能去哪里（顺序即界面上的按钮顺序）。 */
const EXPECTED = {
  待处理: ['处理中'],
  处理中: ['待确认'],
  待确认: ['已关闭', '处理中'],
  已关闭: [],
}

const ALL = ['待处理', '处理中', '待确认', '已关闭']

describe('转移表与后端一致', () => {
  test('四个状态就是看板的四列', () => {
    expect(FOLLOW_UP_STATUSES).toEqual(ALL)
  })

  test.each(ALL)('「%s」的可达状态', (from) => {
    expect(nextTransitions(from).map((t) => t.target)).toEqual(EXPECTED[from])
  })

  test('穷举 4×4：canTransition 与期望表逐格一致', () => {
    for (const from of ALL) {
      const got = ALL.filter((to) => canTransition(from, to)).sort()
      expect(got, `从「${from}」出发`).toEqual([...EXPECTED[from]].sort())
    }
  })

  test('已关闭是终态：任何状态都进不去，也出不来', () => {
    for (const from of ALL) {
      expect(canTransition(from, '已关闭') && from !== '待确认').toBe(false)
    }
    expect(nextTransitions('已关闭')).toEqual([])
  })

  test('不存在的状态不给任何转移（不猜）', () => {
    expect(nextTransitions('已完成')).toEqual([])
    expect(canTransition('已完成', '处理中')).toBe(false)
    expect(canTransition(undefined, '处理中')).toBe(false)
  })
})

describe('按钮文案与主次', () => {
  test('四步的文案说清这一步做什么', () => {
    expect(transitionLabel('待处理', '处理中')).toBe('开始处理')
    expect(transitionLabel('处理中', '待确认')).toBe('提交复验')
    expect(transitionLabel('待确认', '已关闭')).toBe('通过')
    expect(transitionLabel('待确认', '处理中')).toBe('不通过')
  })

  test('只有「不通过」是退回（tone=default），其余是主操作', () => {
    const tones = Object.fromEntries(
      ALL.flatMap((from) => nextTransitions(from).map((t) => [`${from}→${t.target}`, t.tone])),
    )
    expect(tones).toEqual({
      '待处理→处理中': 'primary',
      '处理中→待确认': 'primary',
      '待确认→已关闭': 'primary',
      '待确认→处理中': 'default',
    })
  })

  test('isRejectAction 只认退回那一步，缺字段 / 空值都算不是', () => {
    const reject = nextTransitions('待确认').find((t) => t.target === '处理中')
    expect(isRejectAction(reject)).toBe(true)
    for (const from of ALL) {
      for (const t of nextTransitions(from)) {
        if (from === '待确认' && t.target === '处理中') continue
        expect(isRejectAction(t)).toBe(false)
      }
    }
    expect(isRejectAction(undefined)).toBe(false)
    expect(isRejectAction(null)).toBe(false)
    expect(isRejectAction({})).toBe(false)
  })

  test('动作带的 key 是「来源→目标」，两处入口靠它对齐', () => {
    expect(nextTransitions('待确认').map((t) => t.key)).toEqual(['待确认→已关闭', '待确认→处理中'])
  })
})

describe('终态说明', () => {
  test('只有已关闭给说明，其余三个状态不给', () => {
    expect(terminalNote('已关闭')).toBe('已结束，不能再改')
    for (const s of ['待处理', '处理中', '待确认']) {
      expect(terminalNote(s)).toBe('')
    }
  })

  test('actionsFor 的 primary 与 all 是同一组（不再有重复的下拉）', () => {
    for (const s of ALL) {
      const a = actionsFor({ status: s })
      expect(a.primary).toEqual(a.all)
      expect(a.all.map((t) => t.target)).toEqual(EXPECTED[s])
      expect(a.terminal).toBe(terminalNote(s))
    }
  })
})

describe('runTransition', () => {
  const mkApi = () => ({
    startFollowUp: vi.fn(async () => 'started'),
    resolveFollowUp: vi.fn(async () => 'resolved'),
    verifyFollowUp: vi.fn(async () => 'verified'),
  })

  test('每条合法转移只调它对应的那条命令', async () => {
    const api = mkApi()
    await expect(runTransition('待处理', '处理中', api, 'f1')).resolves.toBe('started')
    expect(api.startFollowUp).toHaveBeenCalledWith('f1')
    expect(api.resolveFollowUp).not.toHaveBeenCalled()
    expect(api.verifyFollowUp).not.toHaveBeenCalled()

    await runTransition('处理中', '待确认', api, 'f1')
    expect(api.resolveFollowUp).toHaveBeenCalledWith('f1', {})

    await runTransition('待确认', '已关闭', api, 'f1')
    expect(api.verifyFollowUp).toHaveBeenCalledWith('f1', { passed: true })
  })

  test('打回把理由原样带给服务端', async () => {
    const api = mkApi()
    await runTransition('待确认', '处理中', api, 'f1', { reason: '登录页还是崩' })
    expect(api.verifyFollowUp).toHaveBeenCalledWith('f1', { passed: false, reason: '登录页还是崩' })
  })

  test('非法转移在本地就挡住，一个请求都不发', async () => {
    const api = mkApi()
    await expect(runTransition('待处理', '已关闭', api, 'f1')).rejects.toThrow(
      '状态机不支持把「待处理」改成「已关闭」',
    )
    expect(api.startFollowUp).not.toHaveBeenCalled()
    expect(api.resolveFollowUp).not.toHaveBeenCalled()
    expect(api.verifyFollowUp).not.toHaveBeenCalled()
  })

  test('未知来源状态同样不发请求', async () => {
    const api = mkApi()
    await expect(runTransition('已完成', '处理中', api, 'f1')).rejects.toThrow('状态机不支持')
    expect(api.startFollowUp).not.toHaveBeenCalled()
  })

  test('服务端拒绝时原样抛出（界面要能显示原因）', async () => {
    const api = mkApi()
    api.startFollowUp = vi.fn(async () => {
      throw new Error('409 工单不存在')
    })
    await expect(runTransition('待处理', '处理中', api, 'f1')).rejects.toThrow('409 工单不存在')
  })
})
