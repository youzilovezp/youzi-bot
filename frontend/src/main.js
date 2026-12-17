import { createApp } from 'vue'
import { createPinia } from 'pinia'
import naive from './naive.js'
import VxeTable from 'vxe-table'
import 'vxe-table/es/style.css'
import App from './App.vue'
import router from './router.js'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(naive)
app.use(VxeTable)
app.mount('#app')
