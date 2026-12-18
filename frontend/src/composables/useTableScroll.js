/**
 * 表格刷新保滚动位置（滚动锚定）。
 *
 * vxe-table 的 `:data` 换一批数组时会重算行高，滚动容器被重置到顶部。
 * 判打回 / 判通过后列表原地刷新，用户刚看的那一行就会跑出视野——
 * 这就是「刷新即失位」。这里在数据变化前记下 getScroll().scrollTop，
 * 变化后下一帧用 scrollTo 还回去（行数更少时 vxe 自己会夹紧到最大可滚）。
 *
 * 用法：
 *   const tableRef = ref(null)
 *   useTableScroll(tableRef, rounds)   // rounds 是 computed 的数组
 */

import { nextTick, ref, watch } from 'vue'

export function useTableScroll(dataRef) {
  const tableRef = ref(null)
  let savedTop = 0

  watch(
    dataRef,
    () => {
      // 数据刚变：先读当前滚动值（vxe 尚未重排）
      const t = tableRef.value
      if (t && typeof t.getScroll === 'function') {
        try {
          savedTop = t.getScroll().scrollTop || 0
        } catch {
          savedTop = 0
        }
      }
      nextTick(() => {
        const el = tableRef.value
        if (!el || typeof el.scrollTo !== 'function' || !savedTop) return
        try {
          el.scrollTo(null, savedTop)
        } catch {
          /* 表格已卸载：忽略 */
        }
      })
    },
    { flush: 'pre' }
  )

  return { tableRef, resetScroll: () => (savedTop = 0) }
}
