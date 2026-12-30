/**
 * 全局反馈入口：错误/成功提示与确认弹窗。
 *
 * 吐司走 Reka 的 `createToastManager()`：它是一个**不依赖组件树**的
 * 单例，`api` 层与事件回调里直接 import 就能发提示（naive-ui 的
 * `useMessage()` 只能从 provider 的子孙组件里注入，拿不到）。
 *
 * 确认弹窗走 `confirm()`：返回一个 Promise<boolean>，由 YzConfirmHost
 * （挂在 App 根部的组件）订阅状态并渲染。
 *
 * 之前全站 23 处 `alert()` / `confirm()` 的问题：
 *   - 阻塞主线程，输入框和滚动全冻住；
 *   - 无法标注是字段错误还是全局错误，也没有 aria-live；
 *   - 样式与系统弹窗割裂，在触屏/窄屏上体验尤其差。
 */
import { createToastManager } from 'reka-ui'
import { ref } from 'vue'

/** 吐司管理器：交给 <YzToaster :manager> 渲染 */
export const toastManager = createToastManager()

/** 把任意错误转成一句人话。 */
export function errorText(err) {
  if (!err) return '操作失败'
  if (typeof err === 'string') return err
  if (err.message) return err.message
  return String(err)
}

function send(status, content, duration) {
  toastManager.add({ status, description: content, duration })
}

export const notify = {
  success(content) {
    send('success', content, 2500)
  },
  info(content) {
    send('info', content, 3000)
  },
  warning(content) {
    send('warning', content, 4000)
  },
  /** 错误保留 6 秒：用户要时间看清服务端拒绝原因（悬停暂停由 Reka 内置）。 */
  error(err) {
    const text = errorText(err)
    console.error('[notify.error]', text)
    send('error', text, 6000)
  },
}

/* ── 确认弹窗 ─────────────────────────────────────────────────────── */

/** 当前确认框的状态；YzConfirmHost 读它渲染 */
export const confirmState = ref(null)

/**
 * 确认弹窗（替代 window.confirm）。返回 Promise<boolean>。
 * Esc / 点叉 / 取消都算 false。
 *
 * 同一时间只有一个确认框：后一个进来时前一个按「取消」结算
 * （否则两个叠加，焦点会被后一个抢走，前一个的 Promise 永远不 settle）。
 */
export function confirm({
  title = '请确认',
  content = '',
  positiveText = '确定',
  negativeText = '取消',
  type = 'warning',
} = {}) {
  return new Promise((resolve) => {
    if (confirmState.value) confirmState.value.settle(false)
    let settled = false
    const settle = (v) => {
      if (settled) return
      settled = true
      if (confirmState.value?.settle === settle) confirmState.value = null
      resolve(v)
    }
    confirmState.value = {
      show: true,
      title,
      content,
      positiveText,
      negativeText,
      type,
      settle,
    }
  })
}

/** 确认框的三个出口（YzConfirmHost 调） */
export function resolveConfirm(v) {
  confirmState.value?.settle(v)
}
