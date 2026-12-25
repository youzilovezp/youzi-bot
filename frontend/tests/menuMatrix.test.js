/**
 * 角色与菜单可见性。
 *
 * 矩阵抄自模块头的用户口径；另加一组「不能出现必然 403 的入口」的交叉检查：
 * 后端 can_verdict / can_view_team_metrics 只看角色、不看管理员标记，
 * 所以被设为管理员的研发不能因此看到「验收」「度量」入口。
 */
import { describe, expect, test } from 'vitest'

import {
  MENU_BY_ROLE,
  ROLE_LABELS,
  canSeeMenu,
  canSeeSpaces,
  canSeeTeamMetrics,
  roleName,
} from '../src/menuMatrix.js'

const PATHS = [
  '/board',
  '/projects',
  '/defects',
  '/acceptance',
  '/metrics',
  '/notifications',
  '/users',
  '/spaces',
  '/settings',
]

const ROLES = ['dev', 'qa', 'product', 'admin']

/** 用户口径：每个角色默认看得到哪些入口。 */
const BASE = {
  dev: ['/board', '/projects', '/defects', '/settings', '/notifications'],
  qa: ['/projects', '/defects', '/acceptance', '/settings', '/notifications'],
  product: [
    '/projects',
    '/defects',
    '/acceptance',
    '/settings',
    '/notifications',
    '/spaces',
    '/metrics',
  ],
  admin: PATHS,
}

describe('角色名', () => {
  test('只有四个角色，没有 lead', () => {
    expect(Object.keys(ROLE_LABELS).sort()).toEqual(['admin', 'dev', 'product', 'qa'])
  })

  test('四个角色说人话', () => {
    expect(roleName('dev')).toBe('研发')
    expect(roleName('qa')).toBe('测试')
    expect(roleName('product')).toBe('产品')
    expect(roleName('admin')).toBe('管理员')
  })

  test('未知角色回退到原值，不猜成管理员', () => {
    expect(roleName('lead')).toBe('lead')
    expect(roleName('pm')).toBe('pm')
    expect(roleName(undefined)).toBeUndefined()
  })
})

describe('菜单矩阵', () => {
  test.each(ROLES)('「%s」的默认菜单与用户口径一致', (role) => {
    expect(MENU_BY_ROLE[role]).toEqual(BASE[role])
  })

  test.each(ROLES)('「%s」逐个入口判定与矩阵一致', (role) => {
    for (const p of PATHS) {
      expect(canSeeMenu(role, p)).toBe(BASE[role].includes(p))
    }
  })

  test('管理员标记只解锁「人员」「空间」两个入口', () => {
    for (const role of ['dev', 'qa', 'product']) {
      expect(canSeeMenu(role, '/users', true)).toBe(true)
      expect(canSeeMenu(role, '/spaces', true)).toBe(true)
      for (const p of PATHS) {
        if (p === '/users' || p === '/spaces' || BASE[role].includes(p)) continue
        expect(canSeeMenu(role, p, true)).toBe(false)
      }
    }
  })

  test('未知角色什么入口都看不到（标记也不解锁）', () => {
    for (const p of PATHS) {
      expect(canSeeMenu('lead', p)).toBe(false)
      expect(canSeeMenu('lead', p, true)).toBe(false)
      expect(canSeeMenu(undefined, p, true)).toBe(false)
    }
  })
})

describe('不给出必然 403 的入口', () => {
  test('团队度量只看角色：被设为管理员的研发 / 测试仍然看不到', () => {
    expect(canSeeTeamMetrics('product')).toBe(true)
    expect(canSeeTeamMetrics('admin')).toBe(true)
    expect(canSeeTeamMetrics('dev')).toBe(false)
    expect(canSeeTeamMetrics('qa')).toBe(false)
    expect(canSeeTeamMetrics('dev', true)).toBe(false)
    expect(canSeeTeamMetrics('qa', true)).toBe(false)
    expect(canSeeTeamMetrics('lead', true)).toBe(false)
  })

  test('菜单里看得到「度量」的角色，必须也能看团队层（否则点进去就 403）', () => {
    for (const role of ROLES) {
      for (const flag of [false, true]) {
        if (canSeeMenu(role, '/metrics', flag)) {
          expect(canSeeTeamMetrics(role, flag)).toBe(true)
        }
      }
    }
  })

  test('菜单里看得到「空间」的角色，必须也能看空间列表', () => {
    for (const role of ROLES) {
      for (const flag of [false, true]) {
        if (canSeeMenu(role, '/spaces', flag)) {
          expect(canSeeSpaces(role, flag)).toBe(true)
        }
      }
    }
  })

  test('被设为管理员的研发看不到「验收」：判结论只看角色', () => {
    expect(canSeeMenu('dev', '/acceptance', true)).toBe(false)
    expect(canSeeMenu('qa', '/acceptance')).toBe(true)
  })
})

describe('空间可见性', () => {
  test('产品只读可见；管理员标记解锁；其余角色看不到', () => {
    expect(canSeeSpaces('product')).toBe(true)
    expect(canSeeSpaces('admin')).toBe(true)
    expect(canSeeSpaces('dev')).toBe(false)
    expect(canSeeSpaces('qa')).toBe(false)
    expect(canSeeSpaces('dev', true)).toBe(true)
    expect(canSeeSpaces('qa', true)).toBe(true)
    expect(canSeeSpaces('lead', true)).toBe(true)
  })
})
