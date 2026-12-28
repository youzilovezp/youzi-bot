/**
 * 数字滚动：数据里的数字变了，界面上从旧值滚到新值。
 *
 * 用法：
 *   const shown = useRollingNumber(() => stats.total)
 *   // 模板：{{ shown }}
 *
 * 为什么不用指令（v-roll-number 之类）：
 *   指令会直接改元素的 textContent，而 Vue 的虚拟 DOM 也会把模板里的值
 *   写回同一个节点 —— 两边都写同一个文本，结果是滚动刚起步就被框架覆盖，
 *   数字在「旧值 → 新值」之间闪。指令还会在每次渲染时重新触发，
 *   滚动中途又来一次。
 *   用 watch 驱动就没这个问题：动画期间显示的是 ref 里的中间值，
 *   模板读的就是它，框架与动画是同一个数据源。
 *
 * 首次不滚：用户第一次看到页面时数字已经在那里，从 0 滚起来会让人
 * 以为还在加载。所以第一次只记基线。
 *
 * reduced-motion：直接落到新值，不播（见 motion.js 的 animateNumber）。
 */
import { ref, watch } from 'vue'
import { animateNumber } from '../motion.js'

/**
 * @param {function} source 返回目标数字的函数（通常是一个 computed）
 * @param {object} [opts]
 * @param {number} [opts.duration] 滚动时长（ms）
 * @returns {import('vue').Ref<number>} 当前应当显示的数字
 */
export function useRollingNumber(source, opts = {}) {
  const shown = ref(source())
  let animation = null

  // watch 默认不在首次触发（没有 immediate），所以第一次被调用时
  // 说明数据已经变过一次 —— 那正是该滚的时候。
  watch(source, (next) => {
    if (typeof next !== 'number' || !Number.isFinite(next)) return
    if (next === shown.value) return

    animation?.pause?.()
    animation = animateNumber({ v: shown.value }, shown.value, next, (v) => {
      shown.value = v
    }, () => {
      shown.value = next
    }, { duration: opts.duration })
  })

  return shown
}
