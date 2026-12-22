/**
 * 新手引导的开关与「是否看过」状态。
 *
 * 状态存在浏览器 localStorage 里（每个浏览器一份），不区分管理员与普通成员：
 * 任何登录用户都能在「设置」里自己开关，也能重新播放。
 *
 * 两个键分开记：
 *   - enabled：用户在设置里开的开关，默认开启；关掉后不再自动弹出；
 *   - seen：看过（看完或跳过）一次后就记下，之后不再自动弹出，但不影响开关本身。
 * 分开的原因：开关是用户的偏好，seen 是「别反复打扰」的哨兵；
 * 只看 seen 会让设置里的开关无法生效，只看 enabled 又会让引导每次进系统都弹。
 */
import { ref } from 'vue'

export const ONBOARDING_ENABLED_KEY = 'pmtool_onboarding_enabled'
export const ONBOARDING_SEEN_KEY = 'pmtool_onboarding_seen'

function readFlag(key) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeFlag(key, value) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* 隐私模式 / 配额满：本次会话照常生效，刷新后回到默认值 */
  }
}

/** 默认开启：新用户第一次进来就能看到引导 */
export const onboardingEnabled = ref(readFlag(ONBOARDING_ENABLED_KEY) !== '0')
/** 看完或跳过一次就算看过，之后不再自动弹出（设置里仍能重播） */
export const onboardingSeen = ref(readFlag(ONBOARDING_SEEN_KEY) === '1')
/** 引导是否正在显示 */
export const onboardingOpen = ref(false)

/** 立即播放引导（设置里的「重新播放」、打开开关时用） */
export function startOnboarding() {
  onboardingOpen.value = true
}

/** 设置里的开关：关掉时如果正开着引导，一起收掉 */
export function setOnboardingEnabled(enabled) {
  onboardingEnabled.value = Boolean(enabled)
  writeFlag(ONBOARDING_ENABLED_KEY, enabled ? '1' : '0')
  if (!enabled) onboardingOpen.value = false
}

/** 正常结束或点「跳过引导」：关掉并记下「已看过」 */
export function finishOnboarding() {
  onboardingOpen.value = false
  onboardingSeen.value = true
  writeFlag(ONBOARDING_SEEN_KEY, '1')
}

/** 不记「已看过」的关闭（登出等）：下次登录仍按开关与 seen 决定 */
export function dismissOnboarding() {
  onboardingOpen.value = false
}

/** 登录后进入业务页时调用：开着、没看过、当前没在显示，才自动弹一次 */
export function maybeAutoStartOnboarding() {
  if (!onboardingEnabled.value || onboardingSeen.value || onboardingOpen.value) return false
  onboardingOpen.value = true
  return true
}
