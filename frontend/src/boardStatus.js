/**
 * 看板状态四档（人工表态）。
 *
 * 与后端 `services/spaces.py` 的 `BOARD_STATUSES` 是同一份取值（改一处要同步）。
 * 它**不是**「项目阶段」：阶段由轮次派生、不可手写；看板状态是负责人对进度
 * 的一句人工表态，不参与任何口径计算。配色放在 styles/app.css 的 `.bl-status--*`。
 */
export const BOARD_STATUSES = ['暂无状态', '正常进度', '存在风险', '偏离进度']

/** 状态 → CSS 类（颜色都定义在 styles/app.css，.vue 里不写色值） */
export const BOARD_STATUS_CLASS = {
  暂无状态: 'bl-status--none',
  正常进度: 'bl-status--ok',
  存在风险: 'bl-status--risk',
  偏离进度: 'bl-status--off',
}

export function boardStatusClass(status) {
  return BOARD_STATUS_CLASS[status] || 'bl-status--none'
}
