/**
 * 动效层：motion-v（Motion for Vue）的薄封装。
 *
 * 2026-12-29 从 anime.js 换成 motion-v：
 *   - anime.js 只能做「元素出现后依次浮现」，做不了**共享布局**（layoutId）——
 *     看板卡片换列、指标卡展开成详情这类「同一个东西换了位置」的过渡，
 *     是视觉冲击力的大头，anime.js 只能靠手写 FLIP；
 *   - motion-v 是 Motion 官方的 Vue 版，spring / layout / gesture / exit 都有，
 *     `<motion.div layout>` 一行就够；
 *   - 同一套缓动与时长，避免「两个动效库各调各的、同屏两种手感」。
 *
 * **reduced-motion 是硬约束**：用户开了系统「减少动态效果」时，
 * 所有动效必须变成「立刻到位」。这里在入口统一拦一道，
 * 不让每个调用点各写一遍判断（漏一处就等于没做）。
 *
 * 画布规则（见 styles/tokens.css 的 var(--yz-ease) / --yz-dur-*）：
 *   一条进场曲线 + 三档时长；主体只走 transform / opacity。
 *   **列表行与表格行不做逐项入场编排**（一屏 500 行时每帧代价 ×500）——
 *   enterList 只给「卡片」这种几十个以内的集合用。
 */
import { animate, stagger } from 'motion-v'
import { prefersReducedMotion } from './composables/useReducedMotion.js'

/**
 * 画布规定的动效参数。
 *
 * motion-v 用**秒**（framer-motion 的约定），CSS 用毫秒 —— 两边别混。
 * 曲线与 styles/tokens.css 的 var(--yz-ease) / var(--yz-ease-exit) 是同一条。
 */
export const MOTION = {
  duration: 0.18,
  durationFast: 0.12,
  durationSlow: 0.2,
  /** 进场曲线：cubic-bezier(0.16, 1, 0.3, 1) */
  ease: [0.16, 1, 0.3, 1],
  /** 退场曲线：cubic-bezier(0.32, 0.72, 0, 1) */
  easeExit: [0.32, 0.72, 0, 1],
  /** 位移上限 —— 超过就不是「克制」而是「晃」。 */
  rise: 6,
  /** 弹簧：卡片换列、浮层出现用。stiffness/damping 偏「稳」，不弹跳。 */
  spring: { type: 'spring', stiffness: 420, damping: 38, mass: 0.9 },
}

/**
 * 播一段动画；用户要求减少动态效果时**立刻落到终态**。
 *
 * 不是「跳过动画」而是「跳过过程」：元素的最终状态必须和动画播完一样。
 * 元素初始态由 CSS 控制（opacity: 0），所以这里要显式把终态写回去，
 * 否则在 reduced-motion 下元素会永远透明。
 *
 * @param {Element|Element[]|string} targets 目标元素或选择器
 * @param {object} keyframes motion-v 的关键帧
 * @param {object} [options] motion-v 的选项（duration / ease / delay…）
 * @returns {object|null} 动画控制句柄；reduced-motion 下返回 null
 */
export function play(targets, keyframes, options = {}) {
  const els = resolveTargets(targets)
  if (!els.length) return null
  if (prefersReducedMotion()) {
    applyFinalState(els, keyframes)
    return null
  }
  return animate(els, keyframes, { duration: MOTION.duration, ease: MOTION.ease, ...options })
}

/**
 * reduced-motion 下把终态直接写上去。
 *
 * 只处理动画会改的属性：opacity / transform（x / y / scale）。
 * 其它属性（颜色、阴影）由 CSS 自身的 transition 处理，
 * 而 CSS 的 transition 在 reduced-motion 下已经被全局媒体查询压成 0.01ms。
 */
function applyFinalState(els, keyframes) {
  const opacity = lastOf(keyframes.opacity)
  const x = lastOf(keyframes.x)
  const y = lastOf(keyframes.y)
  const scale = lastOf(keyframes.scale)
  for (const el of els) {
    if (opacity !== undefined) el.style.opacity = String(opacity)
    const parts = []
    if (x !== undefined && x !== 0) parts.push(`translateX(${x}px)`)
    if (y !== undefined && y !== 0) parts.push(`translateY(${y}px)`)
    if (scale !== undefined && scale !== 1) parts.push(`scale(${scale})`)
    el.style.transform = parts.length ? parts.join(' ') : ''
  }
}

/** 关键帧可能是 `[from, to]` 或单值；取终值。 */
function lastOf(value) {
  if (Array.isArray(value)) return value[value.length - 1]
  return value
}

/**
 * 把选择器 / 单元素 / 元素数组 / NodeList 统一成元素数组。
 *
 * NodeList 必须单独认：`Array.isArray(NodeList)` 是 false，
 * 落到最后的分支会被包成 `[NodeList]` 整包传给 animate，
 * 动效直接不播（querySelectorAll 的返回值就是 NodeList，调用点很常见）。
 */
function resolveTargets(targets) {
  if (!targets) return []
  if (typeof targets === 'string') return Array.from(document.querySelectorAll(targets))
  if (Array.isArray(targets)) return targets.filter(Boolean)
  if (typeof NodeList !== 'undefined' && targets instanceof NodeList) return Array.from(targets)
  return [targets]
}

/**
 * 卡片集合入场：元素从下方 6px 处淡入，逐个错开。
 *
 * **只给卡片用**（几十个以内）。表格行 / 列表行不做逐项入场 ——
 * 一屏 500 行时每帧代价 ×500，而且和「数据要看得清」直接冲突。
 *
 * @param {Element[]|string} targets
 * @param {object} [opts]
 * @param {number} [opts.delay] 额外的起始延迟（秒）
 * @param {number} [opts.stagger] 每个之间的间隔（秒）
 * @returns {object|null}
 */
export function enterList(targets, opts = {}) {
  const els = resolveTargets(targets)
  if (!els.length) return null
  const { delay = 0, stagger: gap = 0.026, rise = MOTION.rise } = opts

  if (prefersReducedMotion()) {
    for (const el of els) {
      el.style.opacity = '1'
      el.style.transform = ''
    }
    return null
  }

  // rise = 0 时只淡入不位移。带交互的元素（按钮、输入框）用这一档：
  // 元素在动的时候点击会落空 —— 自动化点不到，人手也容易点空。
  return animate(
    els,
    { opacity: [0, 1], y: [rise, 0] },
    {
      duration: MOTION.duration,
      delay: stagger(gap, { startDelay: delay }),
      ease: MOTION.ease,
    },
  )
}

/**
 * 数字滚动：把一个数从旧值滚到新值，过程中由调用方决定怎么渲染。
 *
 * 与直接改 textContent 的区别：把每帧的值交给调用方，
 * 于是「3 天」这种带单位的文本可以只滚数字段。
 *
 * 走的是 `animate(number, to)` 这个重载（不是 object 重载）：
 * 它的 onUpdate 拿到的就是**当前数值本身**，不用再去读 state。
 *
 * @param {number} from 起始值
 * @param {number} to 目标值
 * @param {function} onFrame 每帧回调，参数是当前值
 * @param {function} [onDone] 结束回调
 * @param {object} [opts]
 * @param {number} [opts.duration] 时长（秒）
 * @returns {object|null} 动画控制句柄（可 .pause()）；reduced-motion 下返回 null
 */
export function animateNumber(from, to, onFrame, onDone, opts = {}) {
  if (prefersReducedMotion() || from === to) {
    onFrame(to)
    onDone?.()
    return null
  }
  return animate(from, to, {
    duration: opts.duration ?? 0.42,
    ease: MOTION.ease,
    onUpdate: (v) => onFrame(v),
    onComplete: () => {
      onFrame(to)
      onDone?.()
    },
  })
}

/**
 * 浮层出现：轻微放大 + 淡入。
 *
 * 幅度很小（0.985 → 1）：浮层是「本来就在那儿，只是刚出现」，
 * 放大幅度会像卡片在跳。
 *
 * @param {Element|string} targets
 * @returns {object|null}
 */
export function appear(targets) {
  return play(
    targets,
    { opacity: [0, 1], scale: [0.985, 1] },
    { duration: MOTION.durationFast },
  )
}

/**
 * FLIP：从元素**原来的位置**滑到它现在的位置。
 *
 * 用来补「vdom 重画把动画打断」的那一段：看板拖拽后整列换 key 重挂载，
 * SortableJS 自己的 150ms 补间随旧节点一起销毁，卡片是「瞬移」过去的。
 * 这里在重挂载**之前**记下 rect，重挂载**之后**用 transform 把它从旧位置拉回来，
 * 再播到 0 —— 视觉上就是一次连续的滑行。
 *
 * 只动 transform（合成层，不触发布局）；reduced-motion 下什么都不做，
 * 卡片直接落在终态。
 *
 * @param {Element} el 重挂载后的新节点
 * @param {DOMRect|{x:number,y:number}} from 旧位置（getBoundingClientRect 的结果）
 * @returns {object|null} 动画控制句柄；reduced-motion 或位移为 0 时返回 null
 */
export function flipFrom(el, from) {
  if (!el || !from) return null
  if (prefersReducedMotion()) return null
  const now = el.getBoundingClientRect()
  const dx = from.x - now.x
  const dy = from.y - now.y
  // 同一位置（没换列 / 落回原位）不播：凭空播一段 0 位移的动画只会闪一下
  if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return null
  return animate(el, { x: [dx, 0], y: [dy, 0] }, { duration: MOTION.durationSlow, ease: MOTION.ease })
}
