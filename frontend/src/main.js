import { createApp } from 'vue'
import { createPinia } from 'pinia'
import naive from './naive.js'
import VxeTable from 'vxe-table'
import 'vxe-table/es/style.css'
import './styles/global.css'
import App from './App.vue'
import router from './router.js'

// 打包后入口 chunk 从 1.2MB 拆成 vendor 三块：见 vite.config.js 的 codeSplitting。
const app = createApp(App)

/**
 * 未捕获错误兜底：组件渲染/生命周期里的异常原本会白屏且只在控制台可见。
 * 这里至少保证界面不崩，并把错误抛给控制台便于排查。
 */
app.config.errorHandler = (err, _instance, info) => {
  console.error(`[vue error] ${info}`, err)
}

app.use(createPinia())
app.use(router)
app.use(naive)
app.use(VxeTable)
app.mount('#app')
