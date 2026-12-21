/**
 * 验收轮次「判通过」的确认文案（验收页与项目详情页共用这一份）。
 *
 * 原句是「第 N 轮通过后不可再打回。」—— 纯断言，没有出路（评审 A4-1，提前承诺）。
 * 用户被告知不可逆，却不知道：不可逆的范围到底是什么、事后还能做什么。
 *
 * 事实（以代码为准）：
 *   - test_round.result 通过后是终态（src/pmtool/state_machines.py：通过 = State(final=True)）；
 *   - 纠错（CORRECTABLE_FIELDS）只有 responsibility / severity / resolved_at /
 *     verified_at 等业绩字段，不含 result —— 改不了本轮结论；
 *   - 重测必须有新一轮：submit_acceptance 只挡「还有待验收轮次」的项目，
 *     通过之后可以重新提交新一轮验收。
 *
 * 所以确认框要写清三件事：范围（这一轮）、纠错的能力边界、出路（重新提交新一轮）。
 */
export function passConfirmText(roundNo) {
  return (
    `第 ${roundNo} 轮判了通过，就不能再打回这一轮了。` +
    '「改记录」能改问题的时间、责任人和严重度，改不了这一轮的通过结论；' +
    '要是判错了想重测，重新提交一轮验收就行，这一轮的「通过」会留着。'
  )
}
