/**
 * 新手引导的流程内容。
 *
 * 引导是「唯一一次主动教学」的地方 —— 写错了不是文案的错，是把用户
 * 引到一条死路上，或者让他看一屏没人看的字。所以这组断言守三件事：
 *
 *   1. 入口不写死路：列出来的必须真是这个角色在侧栏里看得到的
 *   2. 真的精简了：列出的必须严格少于该角色可见的菜单总数
 *   3. 第 3 步与第 4 步自洽：任务说去哪儿干，入口清单里就得有那个地方
 */
import { describe, expect, test } from 'vitest'

import { MENU_BY_ROLE } from '../src/menuMatrix.js'
import { entriesFor, roleTask } from '../src/onboardingFlow.js'

const ROLES = ['dev', 'qa', 'product', 'admin']

describe('入口清单不是死路', () => {
  for (const role of ROLES) {
    test(`${role}：列出的入口都在这个角色的菜单里`, () => {
      const visible = MENU_BY_ROLE[role] || []
      for (const entry of entriesFor(role)) {
        expect(visible).toContain(entry.path)
      }
    })
  }
})

describe('入口清单是精简过的', () => {
  for (const role of ROLES) {
    test(`${role}：列出的比可见菜单少，且不少于 3 个`, () => {
      const visible = MENU_BY_ROLE[role] || []
      const listed = entriesFor(role)
      expect(listed.length).toBeGreaterThanOrEqual(3)
      expect(listed.length).toBeLessThan(visible.length)
    })
  }

  test('管理员不把九个入口全列出来', () => {
    // 管理员能看九个入口，全列出来是一屏没人看的字，等于没列。
    expect(entriesFor('admin').length).toBeLessThanOrEqual(5)
  })
})

describe('第 3 步与第 4 步自洽', () => {
  for (const role of ROLES) {
    test(`${role}：任务落点都在入口清单里`, () => {
      const listed = entriesFor(role)
      const labels = new Set(listed.map((e) => e.label))
      for (const task of roleTask(role).tasks) {
        expect(labels).toContain(task.where)
      }
    })
  }
})

describe('未知角色兜底', () => {
  test('给通用任务，不猜角色', () => {
    const content = roleTask('nobody')
    expect(content.label).toBe('你')
    expect(content.tasks.length).toBeGreaterThan(0)
  })

  test('未知角色不列任何入口（没有可见菜单就没有入口可指）', () => {
    // 空清单时组件会退化成「去看用法说明」，不是列一屏死路。
    expect(entriesFor('nobody')).toEqual([])
  })
})
