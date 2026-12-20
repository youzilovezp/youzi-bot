/**
 * 健康度信号的界面基准。
 *
 * 「停留天数」= 距最近一次轮次提交 / 进展更新 / 建项目的天数
 * （后端 src/pmtool/services/project_list.py 的 _last_activity，与概览页同一口径）。
 * 之前界面上只有一个数字，没有任何基准：项目 A 停 12 天、B 停 15 天，
 * 用户能排序，但判断不了「算不算差」（评审 A6-1，认知卸载）。
 *
 * 这里给一个**写在界面上**的公开基准：超过 14 天算「停滞」。
 * 数值本身不动（口径不改），只是把判定摆到明面上；「任一风险」筛选项
 * 也顺便补齐了这个信号（原来只覆盖未关 P0/P1 与逾期里程碑，评审 A6-3）。
 *
 * 阈值必须出现在界面上（项目台账筛选条下那行说明 + 停留天数列的「· 停滞」），
 * 只写在文档里等于没给。
 */
export const STALL_DAYS = 14

/** 停留超过 STALL_DAYS 天 → 停滞。null / undefined / 非数字不算。 */
export function isStalled(stayDays) {
  return typeof stayDays === 'number' && stayDays > STALL_DAYS
}
