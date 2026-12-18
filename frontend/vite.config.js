import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 本地 dev 的后端地址：compose 里后端对外是 18000（容器内 8000）；
// 8000 在本机被别的服务占着，所以不要写死 8000。可用 VITE_API_TARGET 覆盖。
const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:18000'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    host: '127.0.0.1',
    proxy: { '/api': apiTarget },
  },
  build: {
    // 入口 chunk 原本 1.2MB（含 naive-ui + vxe-table）。按库拆开：
    // 业务代码改动时用户不用重下这两个大库，也避免首页阻塞在一个巨型包上。
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'vxe', test: /node_modules[\\/](vxe-table|@vxe-ui|xe-utils)/ },
            { name: 'naive', test: /node_modules[\\/]naive-ui/ },
            { name: 'vendor', test: /node_modules[\\/](vue|vue-router|pinia|@vue)[\\/]/ },
          ],
        },
      },
    },
  },
})
