/**
 * 卡片跨列移动的空间连续性（FLIP）。
 *
 * 问题：看板拖拽后，卡片是从旧位置**瞬间跳**到新位置的 ——
 * 松手那一帧 x 从 366 跳到 532、y 从 190 跳到 356，中间没有任何过渡帧。
 * 原因有两层：
 *   1. SortableJS 搬 DOM 节点，Vue 的 vdom 不知道；
 *      为了不让同一张卡在两列出现两份，我们把搬过去的旧节点摘掉，
 *      位置交给 Vue 重画（见 FollowUps.vue 的 dropStaleNodes）。
 *   2. Vue 重画 = 节点重建 = 新节点没有「旧位置」，
 *      所以就算 SortableJS 的 animation=150 生效，补间的目标节点也已经不在了。
 *
 * 做法（FLIP：First / Last / Invert / Play）：
 *   First —— 移动前量一次卡片的位置（在哪一列、x/y 多少）
 *   Last  —— 移动后量一次新位置
 *   Invert—— 给新节点一个 transform，把它「搬回」旧位置
 *   Play  —— 放掉 transform，让它滑到新位置
 *
 * 为什么要自己写：SortableJS 的补间管的是它自己搬的节点，
 * 而我们最终以 Vue 的 vdom 为准（DOM 由 Vue 画），
 * 两套动画会打架。FLIP 在 Vue 这一侧做，不碰 SortableJS。
 */

import { prefersReducedMotion } from './useReducedMotion.js'

/** 过渡时长：跟 SortableJS 的 animation=150 对齐，拖起来不拖沓 */
const DURATION_MS = 150

/**
 * @param {object} opts
 * @param {() => void} opts.before 移动前调用（在这里量 First）
 * @param {() => void} opts.after  移动后调用（DOM 已更新，在这里量 Last + 播放）
 */
export function useFlipMove({ before, after }) {
  /**
   * 记录每个卡片的当前位置：fid -> { col, x, y }
   * 只在「移动前」采样一次，移动后用它做 Invert。
   */
  let firstPositions = new Map()

  /**
   * 量一次所有可见卡片的位置。
   *
   * 用 offsetLeft/offsetTop 而不是 getBoundingClientRect：
   * 后者**包含 transform 的影响** —— 补间进行中量到的是动画中间的位置，
   * 不是布局位置。回滚时正好会踩这个坑：上一段补间还没停，
   * 此时量到的起点是「动画中间点」，回滚的补间就从那里开始，方向错了。
   *
   * offsetLeft/offsetTop 是布局坐标，不受 transform 影响。
   * 累加到 offsetParent，再加 offsetParent 的视口坐标，得到视口坐标。
   */
  function measure() {
    const m = new Map()
    document.querySelectorAll('.card[data-fid]').forEach((el) => {
      const col = el.closest('.col')?.dataset?.col || ''
      let x = 0
      let y = 0
      let node = el
      while (node && node !== document.body) {
        x += node.offsetLeft
        y += node.offsetTop
        node = node.offsetParent
      }
      const base = node ? node.getBoundingClientRect() : { left: 0, top: 0 }
      m.set(el.dataset.fid, {
        col,
        x: x + base.left,
        y: y + base.top,
        el,
      })
    })
    return m
  }

  /**
   * 移动前：记下每张卡的位置。
   *
   * 可重入：重入时**替换** First（不是合并）。
   * 回滚路径需要重入一次 —— 那时卡片在「乐观放的位置」，
   * 而 First 要的是回滚的起点（乐观位置），不是最初的原列位置。
   */
  function capture() {
    firstPositions = measure()
    before?.()
  }

  /**
   * 是否已经量过 First。
   * 拖拽路径在 onDragStart 就量了（那时节点还在原列）；
   * 按钮/下拉路径没有拖拽，要到命令执行前才量。
   */
  function hasCaptured() {
    return firstPositions.size > 0
  }

  /**
   * 移动后：对每张卡，比较新旧位置。
   * 位置变了就给它一个从旧位置到新位置的补间。
   */
  function play() {
    const last = measure()
    const moved = []

    last.forEach((now, fid) => {
      const prev = firstPositions.get(fid)
      if (!prev) return
      const dx = prev.x - now.x
      const dy = prev.y - now.y
      // 距离太近就不用动了（避免细微抖动）
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return
      moved.push({ el: now.el, dx, dy })
    })

    firstPositions = new Map()
    if (!moved.length) return

    // 「减少动态效果」：直接落位，不补间。
    //
    // 为什么这里要单独判：CSS 的 @media (prefers-reduced-motion: reduce)
    // 只压 CSS 动画与过渡，压不住 Web Animations API —— el.animate() 的
    // 时长是 JS 给的，CSS 那条媒体查询管不到它。不判的话，开了「减少
    // 动态效果」的用户拖拽时照样看到卡片滑过去。
    //
    // 为什么是「不补间」而不是「补间时长压到 0」：压到 0 仍会挂一个
    // 动画对象、仍走一遍合成器；直接不补间更省，也让用户彻底看不到位移。
    if (prefersReducedMotion()) return

    // 先让浏览器提交一次「旧状态」，再设 transform，否则没有起始帧
    void document.body.offsetHeight

    for (const { el, dx, dy } of moved) {
      el.animate(
        [
          { transform: `translate(${dx}px, ${dy}px)` },
          { transform: 'translate(0, 0)' },
        ],
        {
          duration: DURATION_MS,
          easing: 'cubic-bezier(0.2, 0, 0, 1)',
        }
      )
    }
  }

  return { capture, play, hasCaptured, after }
}
