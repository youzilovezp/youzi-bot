/**
 * naive-ui 按需导入（不 import 整个库，也不 app.use(naive) 全量注册）。
 * V1 spike 的坑：naive-ui 组件必须显式 import，漏了会静默不渲染且无报错。
 */
import {
  NConfigProvider,
  NMessageProvider,
  NDialogProvider,
  NButton,
  NModal,
  NCard,
  NSpace,
  NTag,
  NInput,
  NSelect,
  NLayout,
  NLayoutSider,
  NLayoutContent,
  NMenu,
  NTab,
  NTabs,
  NTabPane,
  NSpin,
  NTimeline,
  NTimelineItem,
  NEmpty,
  NDropdown,
  NPopselect,
  NPopover,
  NBreadcrumb,
  NBreadcrumbItem,
  NAlert,
  NCheckbox,
  NDatePicker,
  NSwitch,
} from 'naive-ui'

const components = {
  NConfigProvider,
  NMessageProvider,
  NDialogProvider,
  NButton,
  NModal,
  NCard,
  NSpace,
  NTag,
  NInput,
  NSelect,
  NLayout,
  NLayoutSider,
  NLayoutContent,
  NMenu,
  NTab,
  NTabs,
  NTabPane,
  NSpin,
  NTimeline,
  NTimelineItem,
  NEmpty,
  NDropdown,
  NPopselect,
  NPopover,
  NBreadcrumb,
  NBreadcrumbItem,
  NAlert,
  NCheckbox,
  NDatePicker,
  NSwitch,
}

export default {
  install(app) {
    for (const [name, comp] of Object.entries(components)) {
      app.component(name, comp)
    }
  },
}
