/**
 * 登录态：当前是谁、有没有登录。
 *
 * 之前的问题（人工复查发现）：没登录直接进 /projects，页面只是把 401 当成
 * 一条接口错误显示出来（黄色「加载失败：401 未登录」+ 空表），既不跳登录页，
 * 也没给登录入口 —— 而唯一的登录按钮藏在「设置」页里，未登录的人根本到不了。
 * 现在由路由守卫在进入业务页面前先问一次 /api/auth/me，401 就送去 /login。
 */

import { ref } from 'vue'
import api from './api/index.js'

export const currentUser = ref(null)
let checked = false

/** 问一次后端「我是谁」。结果缓存到刷新 / 登出（刷新会重置模块状态）。 */
export async function resolveAuth(force = false) {
  if (checked && !force) return currentUser.value
  try {
    currentUser.value = await api.me()
  } catch {
    currentUser.value = null
  }
  checked = true
  return currentUser.value
}

export function setUser(user) {
  currentUser.value = user
  checked = true
}

export function clearUser() {
  currentUser.value = null
  checked = true
}
