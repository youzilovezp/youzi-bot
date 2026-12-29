/**
 * 指针位置 → CSS 变量（--pm-mx / --pm-my），供 .pm-spotlight / .pm-glow-edge 取用。
 *
 * 用法：
 *   const { onPointerMove } = useSpotlight()
 *   <div class="kpi pm-spotlight pm-glow-edge" @pointermove="onPointerMove">
 *
 * 为什么写成 CSS 变量而不是让 JS 画渐变：
 *   聚光与描边辉光的**样式**（大小、颜色、羽化）属于设计 token，
 *   写在 primitives.css 里；JS 只提供「指针在哪」这一个事实。
 *   这样换配色不用动 JS，换动效曲线也不用动 JS。
 *
 * 为什么用 pointermove 而不是 mousemove：
 *   触屏也能触发（手指滑动时聚光跟着走），鼠标只是其中一个来源。
 *
 * 事件对象就是 DOM 的 PointerEvent，直接读 offsetX/offsetY —— 相对**事件目标**
 * 的坐标。目标可能是卡片里的子元素（指针在 <span> 上），坐标就相对那个子元素，
 * 聚光会偏。currentTarget 才是绑了指令的那张卡，所以要用
 * getBoundingClientRect 自己算。
 */
export function useSpotlight() {
  /**
   * @param {PointerEvent} e
   */
  function onPointerMove(e) {
    const el = e.currentTarget
    if (!el || typeof el.getBoundingClientRect !== 'function') return
    const r = el.getBoundingClientRect()
    // 写 style 不用 Vue 响应式：这是每帧都变的高频数据，走响应式会触发
    // 组件重渲染（模板里有几十张卡时尤其贵）。直接改 CSS 变量零重渲染。
    el.style.setProperty('--pm-mx', `${Math.round(e.clientX - r.left)}px`)
    el.style.setProperty('--pm-my', `${Math.round(e.clientY - r.top)}px`)
  }

  return { onPointerMove }
}
