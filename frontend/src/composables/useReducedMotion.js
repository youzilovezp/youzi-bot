/**
 * 「减少动态效果」偏好的读取。
 *
 * 为什么需要它：CSS 里的 `@media (prefers-reduced-motion: reduce)`
 * 只能压 CSS 动画与过渡（animation-duration / transition-duration），
 * **压不住 JS 驱动的动画** —— 具体是我们看板拖拽用的两处：
 *
 *   1. FLIP 补间：Web Animations API 的 `el.animate()`，
 *      动画时长由 JS 决定，CSS 的 animation-duration 管不到它；
 *   2. SortableJS 的让位补间（`animation` 选项）：它自己逐帧改 transform，
 *      同样是 JS 驱动。
 *
 * 这两处都不查 `matchMedia`，所以开了「减少动态效果」的用户拖拽时
 * 仍会看到位移动画 —— CSS 里那条媒体查询给了「已经处理好了」的错觉。
 *
 * 为什么是「调用时查」而不是响应式 ref：
 *   - FLIP 的 play() 与 SortableJS 的 animation 选项都在**动作发生的那一刻**
 *     才需要答案，不需要提前订阅变化；
 *   - 响应式 ref 要等 onMounted 才有值，而拖拽可能早于 mount 完成；
 *   - 用户在系统设置里改了偏好，下一次拖拽自然按新偏好走，这已经够用。
 *
 * 用法：
 *   import { prefersReducedMotion } from '../composables/useReducedMotion.js'
 *   if (prefersReducedMotion()) return   // 跳过补间
 *
 * 为什么还要能强制覆盖：回归要能模拟这个偏好（Playwright 的
 * emulate_media），matchMedia 在被模拟的页面里就会返回 true。
 */

const QUERY = '(prefers-reduced-motion: reduce)'

/**
 * 用户当前是否要求减少动态效果。
 *
 * 环境不支持 matchMedia（SSR / 老浏览器）时返回 false —— 那时没有
 * 可用的动画 API 可压，保持原样比瞎猜好。
 */
export function prefersReducedMotion() {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return !!window.matchMedia(QUERY).matches
}
