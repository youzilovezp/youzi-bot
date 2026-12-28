/**
 * 主题（亮色 / 深色）管理。
 *
 * 为什么单独一个模块：深色不是「反色滤镜」，而是整套 token 换值
 * （见 styles/plane.css 的 .dark 块）。换值靠给 <html> 加一个 class，
 * 所以这里只管三件事：
 *   1. 决定用哪个主题；
 *   2. 把决定落到 DOM 上（document.documentElement.classList）；
 *   3. 把决定存下来，下次打开还是这个。
 *
 * **为什么不用 prefers-color-scheme 自动跟随**：
 * 自动跟随意味着「用户选了深色，下次系统切回亮色，界面跟着变」——
 * 用户显式选过的偏好会被系统偏好盖掉。这里做成三态：
 *   'system'（跟随系统，默认）/ 'light' / 'dark'
 * 选 light/dark 就锁死，选 system 才跟随。
 *
 * **落地时机**：必须在 plane.css 加载之后、Vue 挂载之前跑一次，
 * 否则首屏会先闪一下亮色再切深色（FOUC）。main.js 里在 app.mount 前调
 * applyStoredTheme()，且脚本本身是同步的（不 await），保证不阻塞首屏。
 *
 * **与 naive-ui 的关系**：naive-ui 的主题覆盖值（planeTheme.js）是从
 * CSS 变量读真实色值再灌进去的，所以切主题时必须**重新计算**覆盖值，
 * 否则 naive-ui 的组件还是亮色配色。见 planeTheme.js 的 watchTheme()。
 */

/** 存储键：localStorage 里放主题偏好。 */
const STORAGE_KEY = 'youzi.theme'

/** 三种偏好：跟随系统 / 锁定亮色 / 锁定深色。 */
export const THEME_SYSTEM = 'system'
export const THEME_LIGHT = 'light'
export const THEME_DARK = 'dark'

const VALID = new Set([THEME_SYSTEM, THEME_LIGHT, THEME_DARK])

/**
 * 当前偏好（存的是「用户选了什么」，不是「现在实际是什么」）。
 *
 * 读 localStorage 可能抛错（隐私模式 / 配额满），所以包一层 try：
 * 读不到就按 system 走，不能因为存不了偏好就让应用起不来。
 */
export function storedTheme() {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY)
    return VALID.has(v) ? v : THEME_SYSTEM
  } catch {
    return THEME_SYSTEM
  }
}

/**
 * 系统现在偏好哪个。
 *
 * matchMedia 不存在（老浏览器 / SSR）时按亮色走。
 * 注意要读 .matches 而不是 matches 字符串。
 */
export function systemPrefersDark() {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

/**
 * 把偏好算成实际主题：'light' 或 'dark'。
 *
 * 偏好是 'system' 时看系统；锁定时直接用锁定的。
 */
export function resolveTheme(pref = storedTheme()) {
  if (pref === THEME_DARK) return THEME_DARK
  if (pref === THEME_LIGHT) return THEME_LIGHT
  return systemPrefersDark() ? THEME_DARK : THEME_LIGHT
}

/**
 * 把实际主题落到 DOM 上。
 *
 * 只切 class，不动 color-scheme —— plane.css 的 .dark 块里已经写了
 * `color-scheme: dark`，:root 里写了 `color-scheme: light`，
 * 由 CSS 自己管（native-ui 的表单控件、滚动条会跟着走）。
 *
 * 返回实际主题，调用方（planeTheme.js）需要据此重算 naive-ui 覆盖值。
 */
export function applyTheme(theme) {
  const root = document.documentElement
  const isDark = theme === THEME_DARK
  root.classList.toggle('dark', isDark)
  return theme
}

/**
 * 存偏好并立刻生效。
 *
 * 存失败（隐私模式）不抛：主题切换是视觉增强，不该因为存不了就失败。
 */
export function setTheme(pref) {
  const next = VALID.has(pref) ? pref : THEME_SYSTEM
  try {
    window.localStorage.setItem(STORAGE_KEY, next)
  } catch {
    /* 存不了就只在本次会话生效 */
  }
  return applyTheme(resolveTheme(next))
}

/**
 * 应用已存的偏好。首屏用（main.js 在 mount 前调）。
 *
 * 返回实际主题。
 */
export function applyStoredTheme() {
  return applyTheme(resolveTheme())
}

/**
 * 订阅系统主题变化。
 *
 * 只有偏好是 'system' 时系统变化才要跟着变；用户锁定过就不理。
 * 返回取消订阅函数。
 */
export function watchSystemTheme(onChange) {
  if (typeof window === 'undefined' || !window.matchMedia) return () => {}
  const mq = window.matchMedia('(prefers-color-scheme: dark)')
  const handler = () => {
    if (storedTheme() === THEME_SYSTEM) onChange(resolveTheme())
  }
  // addEventListener 是现代 API；addListener 是老 Safari 的兼容路径
  if (mq.addEventListener) {
    mq.addEventListener('change', handler)
    return () => mq.removeEventListener('change', handler)
  }
  mq.addListener(handler)
  return () => mq.removeListener(handler)
}
