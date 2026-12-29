import { createApp } from 'vue'
import { createPinia } from 'pinia'
import naive from './naive.js'
import { zhCN, dateZhCN } from 'naive-ui'
import VxeTable from 'vxe-table'
import 'vxe-table/es/style.css'
// vxe-table 的变量覆盖层：必须在 vxe 的样式之后导入，
// 把表格拉进与正文同一套字体/字号/配色（详见文件头注释）。
import './styles/vxe-table.css'
// 字体自托管（OFL-1.1），不走 CDN：正文 Inter Variable，编号/代码 Geist Mono Variable。
import '@fontsource-variable/inter/wght.css'
import '@fontsource-variable/geist-mono/wght.css'
// 样式三层，顺序即层级：token → 原子原语 → 页面级通用块。
// plane.css 必须最先（后两层全靠 var(--pm-*) 拼出来），primitives 在 global 之前
// （global 里的页面块会覆盖同名原语，例如 .kpi 的过渡）。
import './styles/plane.css'
import './styles/primitives.css'
import './styles/global.css'
// 看板（板栗看板式）视图的视觉层：只在 .bl-* 类上生效，不碰 plane 的 token
import './styles/banli.css'
import './styles/banli-views.css'
import App from './App.vue'
import router from './router.js'
import { setUnauthorizedHandler } from './api/index.js'
import { applyStoredTheme } from './theme.js'

// 首屏前把主题落到 <html> 上。
// 放这里（而不是 App.vue 的 onMounted）是为了不闪：App 挂载后再改 class，
// 用户会先看到一帧亮色再变深色（FOUC）。plane.css 已在此之前 import，
// 所以 .dark 块的 token 覆盖已经就位。
applyStoredTheme()

// 任何接口报 401（会话过期/被吊销）都送去登录页，并记下当前地址。
// 登录页是 public 的，不会递归。
setUnauthorizedHandler(() => {
  const cur = router.currentRoute.value
  if (cur.meta?.public) return
  router.replace({ path: '/login', query: { redirect: cur.fullPath } })
})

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
app.config.globalProperties.$zhCN = zhCN
app.config.globalProperties.$dateZhCN = dateZhCN
app.mount('#app')
