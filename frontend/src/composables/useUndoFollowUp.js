/**
 * 撤销上一次状态变更（看板移动要可逆）。
 *
 * 抽出来是因为「弹窗状态 + 打开函数 + 刷新回调」在 FollowUps.vue 里只占几行，
 * 但那几行会让文件越过 500 行上限（工作守则）。
 * 撤销的规则见 docs/14-ui-review.md：理由必填、留审计、目标状态只来自真实轨迹。
 */
import { ref } from 'vue'
import UndoFollowUpModal from '../components/UndoFollowUpModal.vue'

export function useUndoFollowUp(onUndone) {
  const undoModal = ref(false)
  const undoTarget = ref(null)

  /** 打开撤销弹窗：把工单退回上一次移动前的状态 */
  function openUndo(item) {
    if (!item || !item.can_undo) return
    undoTarget.value = item
    undoModal.value = true
  }

  return { undoModal, undoTarget, openUndo }
}
