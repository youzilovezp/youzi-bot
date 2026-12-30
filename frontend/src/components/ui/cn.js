/**
 * 工具类名合并：变体类在前，调用方传的 class 在后，后者赢。
 *
 * clsx 负责「条件类」（对象 / 数组 / 假值），tailwind-merge 负责
 * 「同属性后写赢」（`px-2 px-4` → `px-4`，`text-sm text-lg` → `text-lg`）。
 * 手写后者会漏：同前缀不同值（text-sm / text-lg）不是简单去重能判的。
 */
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

/**
 * @param {...any} inputs
 * @returns {string}
 */
export function cn(...inputs) {
  return twMerge(clsx(inputs))
}
