/**
 * 表格高度：行少时贴合内容，行多时封顶并在表内滚动。
 *
 * 之前各页把 vxe-table 的 height 写死成 200/320/460/480：两行数据也画一个
 * 460px 的大空框，屏幕上一半是空白。跟 FollowUps 表格视图同一算法
 * （44 + 行数 × 42 + 8，封顶 560），全站共用一份。
 *
 * 返回的是数值（px），vxe-table 的 :height 接受 number。
 */
export function tableHeightFor(rows, { min = 104, max = 560, row = 42, header = 44, pad = 8 } = {}) {
  const n = Array.isArray(rows) ? rows.length : 0
  return Math.min(max, Math.max(min, header + n * row + pad))
}
