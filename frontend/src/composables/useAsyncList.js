/**
 * 列表加载的竞态保护 + 失败保留旧数据。
 *
 * 之前的问题（Acceptance.vue / Projects.vue / Metrics.vue）：
 *   1. `rows.value = await api.rounds(filter)` 直接赋值 —— 连点「待验收 / 全部轮次」
 *      时后返回的旧请求会把新请求的结果盖掉，表格内容和高亮按钮对不上；
 *   2. `catch (e) { console.error(e) }` —— 接口失败时列表变空，用户分不清
 *      「本来没有数据」和「请求挂了」。
 *
 * 用法：
 *   const { data, loading, error, run, stale } = useAsyncList((signal) => api.rounds(filter.value, { signal }))
 *   run()  // 每次发新请求序号 +1，只接受最新一次的响应
 */

import { ref, onUnmounted } from 'vue'

export function useAsyncList(fetcher) {
  const data = ref(null)
  /** 请求失败的原因；成功后清空 */
  const error = ref(null)
  /** 是否正持有上一次成功的数据（失败时 data 不清空，只标 stale） */
  const stale = ref(false)
  const loading = ref(false)
  let seq = 0
  let controller = null

  async function run(...args) {
    const mine = ++seq
    // 取消上一笔：避免旧响应晚到覆盖（也省一次无用的序列化）
    if (controller) controller.abort()
    controller = typeof AbortController !== 'undefined' ? new AbortController() : null
    loading.value = true
    try {
      const result = await fetcher(controller?.signal, ...args)
      if (mine !== seq) return // 过期响应，丢弃
      data.value = result
      error.value = null
      stale.value = false
    } catch (e) {
      if (mine !== seq) return
      // AbortError 是我们自己取消的，不算失败
      if (e && e.name === 'AbortError') return
      error.value = e
      stale.value = data.value != null
    } finally {
      if (mine === seq) loading.value = false
    }
  }

  onUnmounted(() => {
    if (controller) controller.abort()
    seq++
  })

  return { data, loading, error, stale, run }
}
