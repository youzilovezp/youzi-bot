<script setup>
/**
 * 吐司宿主（Reka Toast）。
 *
 * 架构要点（读 Reka 源码确认的）：
 *   - `ToastProvider` **只提供 context**，自己不渲染任何吐司；列表必须由
 *     它的**子组件**调 `useToastManager()` 拿 `toasts` 后自己 v-for 渲染。
 *     所以下面有一个内联子组件 ToastItems。
 *   - `ToastRoot` 的 `toast` prop 传 store 里那个对象（它读 toast.id /
 *     toast.status / toast.updateKey 管开关与重播）。
 *   - `type` 只区分 `foreground` / `background`，影响 aria-live 强度
 *     （foreground = assertive）。成功/错误这类语义靠我们自己加的
 *     `status` 字段做样式，不是 Reka 的概念。
 *   - ToastRoot 默认渲染成 `<li>`，所以 Viewport 用 `<ol>`。
 *
 * 放在右下角：顶部中央会压在工具栏的主操作按钮上（实测截图）。
 */
import { defineComponent, h } from 'vue'
import {
  ToastClose,
  ToastDescription,
  ToastPortal,
  ToastProvider,
  ToastRoot,
  ToastTitle,
  ToastViewport,
  TooltipProvider,
  useToastManager,
} from 'reka-ui'
import { AlertCircle, Check, Info, LucideX } from '@lucide/vue'

defineProps({
  /** createToastManager() 的返回值（见 feedback.js） */
  manager: { type: Object, required: true },
})

const ICONS = { success: Check, error: AlertCircle, warning: AlertCircle, info: Info }

/** 必须在 ToastProvider 之内（注入 context），所以是子组件而不是同层调用 */
const ToastItems = defineComponent({
  name: 'ToastItems',
  setup() {
    const { toasts, close } = useToastManager()
    return () =>
      toasts.value.map((t) => {
        const Icon = ICONS[t.status] || Info
        return h(
          ToastRoot,
          {
            key: t.id,
            toast: t,
            // 错误要打断读屏（assertive），其余用 polite
            type: t.status === 'error' ? 'foreground' : 'background',
            class: ['yz-toast', `yz-toast--${t.status || 'info'}`],
            duration: t.duration,
          },
          {
            default: () => [
              h('span', { class: 'yz-toast__icon', 'aria-hidden': 'true' }, [h(Icon, { size: 15 })]),
              h('div', { class: 'yz-toast__text' }, [
                t.title ? h(ToastTitle, { class: 'yz-toast__title' }, () => t.title) : null,
                t.description
                  ? h(ToastDescription, { class: 'yz-toast__desc' }, () => t.description)
                  : null,
              ]),
              h(
                ToastClose,
                { class: 'yz-toast__close', 'aria-label': '关闭提示', onClick: () => close(t.id) },
                () => h(LucideX, { size: 13, 'aria-hidden': 'true' })
              ),
            ],
          }
        )
      })
  },
})
</script>

<template>
  <ToastProvider :toast-manager="manager" :duration="4000" swipe-direction="right">
    <!-- TooltipRoot 必须包在 TooltipProvider 里（Reka 的注入要求），
         全站只需要一个 Provider，放在这里和吐司一起包住整个应用。 -->
    <TooltipProvider :delay-duration="240">
      <slot />
    </TooltipProvider>
    <ToastPortal>
      <ToastViewport class="yz-toasts" />
    </ToastPortal>
    <ToastItems />
  </ToastProvider>
</template>
