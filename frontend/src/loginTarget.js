/**
 * 登录成功后该去哪一页。
 *
 * 单独成模块是为了能测：这个函数曾经把「/login」当成合法跳转目标，
 * 于是登录成功后 router.replace('/login') —— 又回到登录页，永远出不去。
 *
 * 起因链：main.js 里任何接口报 401 都会 router.replace 到
 * /login?redirect=<当前地址>。当前地址**已经是 /login** 时
 * （登录页自己发的接口报 401 就属于这种），redirect 就成了 /login。
 * 于是登录成功 → 跳回 /login → 用户看到「点了登录按钮没反应」。
 *
 * 正确目标只有两种来源：URL 上的 ?redirect=，或 sessionStorage 里
 * 飞书 OAuth 发起时记下的原地址。两者都要排除 /login 自身。
 */

/** sessionStorage 里存「飞书授权回来要去哪」的键。 */
export const TARGET_KEY = 'pmtool_login_redirect'

/** 默认落点。 */
export const DEFAULT_TARGET = '/board'

/**
 * 这个路径能不能作为跳转目标。
 *
 * 要求：以 / 开头（站内路径，不给外站）；且不是 /login 自身。
 *
 * 「/login 自身」的判定要精确：只排除 `/login`、`/login?…`、`/login#…`。
 * 用前缀匹配会把 `/logins` 这种同前缀的业务路径也误伤。
 */
export function isUsableTarget(path) {
  if (typeof path !== 'string') return false
  if (!path.startsWith('/')) return false
  // 「//host」是协议相对 URL，会跳到外站 —— 不能当站内路径
  if (path.startsWith('//')) return false
  if (path === '/login') return false
  if (path.startsWith('/login?') || path.startsWith('/login#')) return false
  return true
}

/**
 * 算出登录成功后要去哪。
 *
 * @param {object} opts
 * @param {string|undefined} opts.redirect URL 上的 ?redirect=
 * @param {string|null} opts.saved sessionStorage 里记的原地址
 * @returns {string} 站内路径
 */
export function resolveLoginTarget({ redirect, saved } = {}) {
  if (isUsableTarget(redirect)) return redirect
  if (isUsableTarget(saved)) return saved
  return DEFAULT_TARGET
}
