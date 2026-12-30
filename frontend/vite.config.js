import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

// 本地 dev 的后端地址：compose 里后端对外是 18000（容器内 8000）；
// 8000 在本机被别的服务占着，所以不要写死 8000。可用 VITE_API_TARGET 覆盖。
const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:18000'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  // vite 的依赖预构建缓存默认写在 node_modules/.vite —— 全机共用一份。
  // 本机常有多个 vite 实例同时跑（隔离验证、并行 agent 的 clone），
  // 它们会互相覆盖同一份预构建产物：后启动的改了 _metadata.json，
  // 先启动的那个还在用旧产物，于是同一个依赖在两个实例里
  // 行为不一致（实测 vue-draggable-plus 在其中一个实例里
  // 报 "Root element not found"，另一个实例完全正常）。
  //
  // 用 VITE_CACHE_DIR 把它按实例隔离开。生产构建不用这个（build 不写缓存）。
  cacheDir: process.env.VITE_CACHE_DIR || undefined,
  server: {
    // 端口可用 FRONTEND_PORT 覆盖；默认 5173。
    // strictPort：端口被占时直接报错，不要静默换到 5174 ——
    // 静默换端口会让隔离验证脚本连到别人的服务，失败信息还极具误导性
    // （实测踩过：脚本以为在测自己的页面，实际测的是同机另一个 vite）。
    port: Number(process.env.FRONTEND_PORT || 5173),
    strictPort: true,
    host: '127.0.0.1',
    proxy: { '/api': apiTarget },
  },
  build: {
    // 入口 chunk 原本 1.2MB（含 naive-ui + vxe-table）。按库拆开：
    // 业务代码改动时用户不用重下这两个大库，也避免首页阻塞在一个巨型包上。
    //
    // 动效层单独成块：动效是「锦上添花」，不该让首屏等它。
    // 入口包有 <100KB 的回归断言（scripts/ui_regression.py D1），
    // 不拆的话加动效就会顶破那条线。
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'vxe', test: /node_modules[\\/](vxe-table|@vxe-ui|xe-utils)/ },
            // Reka UI 单独成块（2026-12-30 换掉 naive-ui 后）：它带
            // @floating-ui、@internationalized/date、@tanstack/vue-virtual、
            // @vueuse/core 等一串传递依赖，不拆的话全落进入口包。
            {
              name: 'reka',
              test: /node_modules[\\/](reka-ui|@floating-ui|@internationalized|@tanstack|aria-hidden|defu|ohash)[\\/]/,
            },
            // 图标库单独成块：lucide 的单个图标是按需打包的，但它的
            // createLucideIcon 运行时与 Icon 组件是共用的。
            { name: 'icons', test: /node_modules[\\/]@lucide[\\/]/ },
            // motion-v 会带进 framer-motion / motion-dom（它把它们列为运行时依赖），
            // 所以这三者要一起分到同一块，否则 framer-motion 会掉进 vendor 或入口。
            {
              name: 'motion',
              test: /node_modules[\\/](motion-v|framer-motion|motion-dom|motion-utils|hey-listen|@vueuse)[\\/]/,
            },
            { name: 'vendor', test: /node_modules[\\/](vue|vue-router|pinia|@vue)[\\/]/ },
          ],
        },
      },
    },
  },
})
