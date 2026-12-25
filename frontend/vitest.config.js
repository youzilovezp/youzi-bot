// 单测只跑纯逻辑模块（状态机 / 格式化 / 菜单矩阵 / 接口层），不需要 DOM，
// 所以 environment 用 node。配置写成纯对象、不 import 'vitest/config'：
// 类型提示对 .js 无意义，而 import 会让「用全局 vitest 跑」解析不到模块。
export default {
  test: {
    include: ['tests/**/*.test.js'],
    environment: 'node',
  },
}
