/**
 * 表格高度：行少贴合内容、行多封顶。
 *
 * 这条规则的存在理由是「两行数据也画一个 460px 的大空框」——
 * 所以要钉的是「空表 / 少行不被撑大」和「多行封顶不撑破屏幕」。
 */
import { describe, expect, test } from 'vitest'

import { tableHeightFor } from '../src/utils/tableHeight.js'

describe('默认参数（44 + 行数×42 + 8，封顶 560）', () => {
  test('没有行时取下限，不给一个 52px 的小条', () => {
    expect(tableHeightFor([])).toBe(104)
  })

  test('少行贴合内容：2 行 = 136', () => {
    expect(tableHeightFor([{}, {}])).toBe(136)
  })

  test('封顶前的最后一行与封顶后的第一行', () => {
    expect(tableHeightFor(new Array(12).fill({}))).toBe(556)
    expect(tableHeightFor(new Array(13).fill({}))).toBe(560)
  })

  test('再多行也不超过上限', () => {
    expect(tableHeightFor(new Array(500).fill({}))).toBe(560)
  })

  test('不是数组一律按 0 行算（调用方传 null 不该崩）', () => {
    expect(tableHeightFor(null)).toBe(104)
    expect(tableHeightFor(undefined)).toBe(104)
    expect(tableHeightFor({ length: 9 })).toBe(104)
  })
})

describe('调用方可覆盖行高与下限', () => {
  test('需求页那组参数（row 40 / header 40 / min 120）', () => {
    expect(tableHeightFor([{}], { row: 40, header: 40, min: 120 })).toBe(120)
    expect(tableHeightFor([{}, {}], { row: 40, header: 40, min: 120 })).toBe(128)
  })

  test('上限只在内容更高时生效，内容更矮时按内容算', () => {
    expect(tableHeightFor(new Array(3).fill({}), { max: 200 })).toBe(178)
    expect(tableHeightFor(new Array(3).fill({}), { max: 150 })).toBe(150)
  })

  test('下限优先于上限：min 比 max 大时取 min', () => {
    // Math.min(max, Math.max(min, …)) —— 下限赢，调用方把两个值配反了也不崩
    expect(tableHeightFor(new Array(3).fill({}), { min: 1000, max: 500 })).toBe(500)
  })
})
