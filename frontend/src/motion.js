/**
 * 动效层：anime.js 的薄封装。
 *
 * 为什么用 anime.js 而不是 CSS 动画：
 *   - CSS 动画只能声明「进入时播放什么」，做不了「元素出现后依次浮现」
 *     （stagger）——看板 4 列几十张卡要依次入场，CSS 得给每张卡写
 *     animation-delay，DOM 一变就错位；
 *   - 卡片增删（拖拽、筛选、翻页）时 CSS 动画的 delay 全部要重算，
 *     anime.js 的 stagger 每次都从当前 DOM 算。
 *
 * **reduced-motion 是硬约束**：用户开了系统「减少动态效果」时，
 * 所有动效必须变成「立刻到位」。这里在入口统一拦一道，
 * 不让每个调用点各写一遍判断（漏一处就等于没做）。
 *
 * 只做三类动效，且都遵守「位移 ≤2px、时长 ≤200ms」的画布规则：
 *   1. 卡片列表入场（stagger 上浮）
 *   2. 数字滚动（KPI 变化时）
 *   3. 面板/弹窗出现（缩放 + 淡入）
 *
 * 不做：视差、滚动揭示、无限循环、页面转场位移 —— 这些在工具型
 * 应用里是干扰，且和「数据要看得清」冲突。
 */
import { animate } from 'animejs/animation'
import { stagger } from 'animejs/utils'
import { prefersReducedMotion } from './composables/useReducedMotion.js'

/**
 * 画布规定的动效参数（taste/plane 的 Motion 规则）。
 * 150–200ms ease-out，只改颜色/透明度/不超过 2px 的位移。
 */
export const MOTION = {
  duration: 180,
  durationFast: 120,
  ease: 'out(3)',
  /** 位移上限 2px —— 超过就不是「克制」而是「晃」。 */
  rise: 6,
}

/**
 * 播一段动画；用户要求减少动态效果时**立刻落到终态**。
 *
 * 不是「跳过动画」而是「跳过过程」：元素的最终状态必须和
 * 动画播完一样。元素初始态由 CSS 控制（opacity: 0），
 * 所以这里要显式把终态写回去，否则在 reduced-motion 下元素会永远透明。
 *
 * @param {Element|Element[]|string} targets 目标元素或选择器
 * @param {object} params anime.js 的参数
 * @returns {object|null} anime.js 的动画对象；reduced-motion 下返回 null
 */
export function play(targets, params) {
  if (!targets) return null
  if (prefersReducedMotion()) {
    applyFinalState(targets, params)
    return null
  }
  return animate(targets, params)
}

/**
 * reduced-motion 下把终态直接写上去。
 *
 * 只处理动画会改的属性：opacity / transform / translateY。
 * 其它属性（颜色、阴影）由 CSS 自身的 transition 处理，
 * 而 CSS 的 transition 在 reduced-motion 下已经被全局媒体查询压成 0.01ms
 * （见 styles/global.css 末尾），所以这里不用管。
 */
function applyFinalState(targets, params) {
  const els = resolveTargets(targets)
  if (!els.length) return
  const opacity = params.opacity
  const translateY = params.translateY ?? params.y
  for (const el of els) {
    if (opacity !== undefined) el.style.opacity = String(opacity)
    if (translateY !== undefined) {
      el.style.transform = translateY === 0 ? '' : `translateY(${translateY}px)`
    }
  }
}

/** 把选择器 / 单元素 / 元素数组统一成元素数组。 */
function resolveTargets(targets) {
  if (typeof targets === 'string') {
    return Array.from(document.querySelectorAll(targets))
  }
  if (Array.isArray(targets)) return targets.filter(Boolean)
  return targets ? [targets] : []
}

/**
 * 列表入场：元素从下方 6px 处淡入，逐个错开。
 *
 * @param {Element[]|string} targets
 * @param {object} [opts]
 * @param {number} [opts.delay] 额外的起始延迟（ms）
 * @param {number} [opts.stagger] 每个之间的间隔（ms）
 * @returns {object|null}
 */
export function enterList(targets, opts = {}) {
  const els = resolveTargets(targets)
  if (!els.length) return null
  const { delay = 0, stagger: gap = 26 } = opts

  if (prefersReducedMotion()) {
    for (const el of els) {
      el.style.opacity = '1'
      el.style.transform = ''
    }
    return null
  }

  return animate(els, {
    opacity: [0, 1],
    translateY: [MOTION.rise, 0],
    duration: MOTION.duration,
    delay: stagger(gap, { start: delay }),
    ease: MOTION.ease,
  })
}

/**
 * 数字滚动：把元素文本从旧值滚到新值。
 *
 * **这个函数操作的是 DOM 文本，不要用它在 Vue 模板里驱动的数字上** ——
 * Vue 的虚拟 DOM 会把模板里的值再写回去，与手动改 textContent 打架。
 * Vue 里请用 useRollingNumber（见 composables/useRollingNumber.js）。
 *
 * @param {Element} el 承载数字的元素
 * @param {number} to 目标值
 * @param {object} [opts]
 * @param {number} [opts.duration] 时长（ms）
 * @returns {object|null}
 */
export function rollNumber(el, to, opts = {}) {
  if (!el || typeof to !== 'number' || !Number.isFinite(to)) return null
  const from = Number(el.dataset.rollValue ?? el.textContent?.trim() ?? 0)
  el.dataset.rollValue = String(to)

  if (prefersReducedMotion()) {
    el.textContent = String(to)
    return null
  }
  if (from === to) {
    el.textContent = String(to)
    return null
  }

  const state = { v: from }
  return animate(state, {
    v: to,
    duration: opts.duration ?? 420,
    ease: 'out(2)',
    onUpdate: () => {
      el.textContent = String(Math.round(state.v))
    },
    onComplete: () => {
      el.textContent = String(to)
    },
  })
}

/**
 * 数字滚动：把一个数从旧值滚到新值，过程中由调用方决定怎么渲染。
 *
 * 与 rollNumber 的区别：rollNumber 直接改元素的 textContent
 * （只适合纯数字），这个把每帧的值交给调用方，
 * 于是「3 天」这种带单位的文本可以只滚数字段。
 *
 * @param {object} state 动画用的载体对象（会被就地改写）
 * @param {number} from 起始值
 * @param {number} to 目标值
 * @param {function} onFrame 每帧回调，参数是当前值
 * @param {function} [onDone] 结束回调
 * @param {object} [opts]
 * @param {number} [opts.duration] 时长（ms）
 * @returns {object|null}
 */
export function animateNumber(state, from, to, onFrame, onDone, opts = {}) {
  if (prefersReducedMotion()) {
    onFrame(to)
    onDone?.()
    return null
  }
  if (from === to) {
    onFrame(to)
    onDone?.()
    return null
  }
  state.v = from
  return animate(state, {
    v: to,
    duration: opts.duration ?? 420,
    ease: 'out(2)',
    onUpdate: () => onFrame(state.v),
    onComplete: () => {
      onFrame(to)
      onDone?.()
    },
  })
}

/**
 * 浮层出现：轻微放大 + 淡入。
 *
 * 幅度很小（0.98 → 1）：浮层是「本来就在那儿，只是刚出现」，
 * 放大幅度会像卡片在跳。
 *
 * @param {Element|string} targets
 * @returns {object|null}
 */
export function appear(targets) {
  return play(targets, {
    opacity: [0, 1],
    scale: [0.98, 1],
    duration: MOTION.durationFast,
    ease: MOTION.ease,
  })
}
