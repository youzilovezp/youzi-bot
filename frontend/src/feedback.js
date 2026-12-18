/**
 * 全局反馈入口：错误/成功提示与确认弹窗。
 *
 * 为什么不各视图直接 `useMessage()`：naive-ui 的 message/dialog 只能从
 * provider 的子孙组件里注入，而 api 层与事件回调里拿不到。这里在
 * FeedbackBridge（App 的 provider 之内）里绑定一次，任何地方 import 即可用。
 *
 * 之前全站 23 处 `alert()` / `confirm()` 的问题：
 *   - 阻塞主线程，输入框和滚动全冻住；
 *   - 无法标注是字段错误还是全局错误，也没有 aria-live；
 *   - 样式与系统弹窗割裂，在触屏/窄屏上体验尤其差。
 */

let _message = null
let _dialog = null

export function bindFeedback({ message, dialog }) {
  _message = message
  _dialog = dialog
}

/** 把任意错误转成一句人话。 */
export function errorText(err) {
  if (!err) return '操作失败'
  if (typeof err === 'string') return err
  if (err.message) return err.message
  return String(err)
}

export const notify = {
  success(content) {
    _message?.success(content, { duration: 2500 })
  },
  info(content) {
    _message?.info(content, { duration: 3000 })
  },
  warning(content) {
    _message?.warning(content, { duration: 4000 })
  },
  /** 错误保留 6 秒且悬停不消失：用户要时间看清服务端拒绝原因。 */
  error(err) {
    const text = errorText(err)
    console.error('[notify.error]', text)
    if (_message) {
      _message.error(text, { duration: 6000, keepAliveOnHover: true })
    }
  },
}

/**
 * 确认弹窗（替代 window.confirm）。返回 Promise<boolean>。
 * Esc / 点叉 / 取消都算 false。
 */
export function confirm({ title = '请确认', content = '', positiveText = '确定', negativeText = '取消', type = 'warning' } = {}) {
  return new Promise((resolve) => {
    if (!_dialog) {
      resolve(window.confirm(`${title}\n${content}`))
      return
    }
    let settled = false
    const done = (v) => {
      if (settled) return
      settled = true
      resolve(v)
    }
    _dialog[type]({
      title,
      content,
      positiveText,
      negativeText,
      maskClosable: false,
      onPositiveClick: () => done(true),
      onNegativeClick: () => done(false),
      onClose: () => done(false),
      onAfterLeave: () => done(false),
    })
  })
}
