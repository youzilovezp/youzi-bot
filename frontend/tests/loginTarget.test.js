/**
 * 登录后的落点计算。
 *
 * 这里钉死一条曾经出过的故障：/login 自身不能作为跳转目标。
 *
 * 起因：main.js 里任何接口报 401 都会 router.replace 到
 * /login?redirect=<当前地址>。当前地址已经是 /login 时（登录页自己
 * 发的接口报 401 就属于这种），redirect 就成了 /login，于是登录成功后
 * router.replace('/login') —— 又回到登录页，永远出不去。
 *
 * 表现：用户点「登录」看着没反应；回归里表现为登录后 15s 仍停在
 * 登录页（wait_leave_login 超时）。
 */
import { describe, expect, test } from 'vitest'

import {
  DEFAULT_TARGET,
  TARGET_KEY,
  isUsableTarget,
  resolveLoginTarget,
} from '../src/loginTarget.js'

describe('isUsableTarget', () => {
  test('站内路径可用', () => {
    expect(isUsableTarget('/projects')).toBe(true)
    expect(isUsableTarget('/metrics?tab=followups')).toBe(true)
    expect(isUsableTarget('/personal/abc-123')).toBe(true)
  })

  test('/login 自身不可用（含带 query 的形式）', () => {
    expect(isUsableTarget('/login')).toBe(false)
    expect(isUsableTarget('/login?redirect=/login')).toBe(false)
    expect(isUsableTarget('/login?redirect=%2Fprojects')).toBe(false)
  })

  test('外站与非法值不可用', () => {
    expect(isUsableTarget('https://example.com')).toBe(false)
    expect(isUsableTarget('//example.com')).toBe(false)
    expect(isUsableTarget('')).toBe(false)
    expect(isUsableTarget(undefined)).toBe(false)
    expect(isUsableTarget(null)).toBe(false)
    expect(isUsableTarget(123)).toBe(false)
  })

  test('/loginxxx 不是 /login，仍可用', () => {
    // 只排除 /login 前缀的登录页本身，别误伤同前缀的业务路径
    expect(isUsableTarget('/logins')).toBe(true)
  })
})

describe('resolveLoginTarget', () => {
  test('URL 上的 redirect 优先', () => {
    expect(resolveLoginTarget({ redirect: '/projects', saved: '/board' })).toBe('/projects')
  })

  test('没有 redirect 时用 sessionStorage 里存的', () => {
    expect(resolveLoginTarget({ redirect: undefined, saved: '/personal/x' })).toBe('/personal/x')
  })

  test('redirect=/login 时落回默认首页（不能跳回登录页）', () => {
    expect(resolveLoginTarget({ redirect: '/login', saved: null })).toBe(DEFAULT_TARGET)
  })

  test('嵌套的 redirect=/login?redirect=… 也落回默认首页', () => {
    expect(resolveLoginTarget({ redirect: '/login?redirect=/login', saved: null })).toBe(
      DEFAULT_TARGET,
    )
  })

  test('redirect 无效但 saved 有效时用 saved', () => {
    expect(resolveLoginTarget({ redirect: '/login', saved: '/projects' })).toBe('/projects')
  })

  test('两者都无效时落回默认首页', () => {
    expect(resolveLoginTarget({})).toBe(DEFAULT_TARGET)
    expect(resolveLoginTarget({ redirect: undefined, saved: null })).toBe(DEFAULT_TARGET)
  })
})

describe('TARGET_KEY', () => {
  test('键名固定（前端与后端约定一致）', () => {
    expect(TARGET_KEY).toBe('pmtool_login_redirect')
  })
})
