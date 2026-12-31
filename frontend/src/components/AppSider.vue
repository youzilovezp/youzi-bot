<script setup>
/**
 * 侧栏导航。
 *
 * 三块：品牌区、分组导航、底部身份行（用法说明 / 主题 / 退出登录）。
 *
 * 侧栏是 chrome 层（不是数据表面），所以允许玻璃与光：底色半透明 + 模糊，
 * 内容区滚动的卡片会从它背后透过去一点。表格/列表/看板列不这么做 ——
 * 背后有几百行字的表面必须不透明（Glass Boundary Rule）。
 *
 * 窄屏（≤900px）收成抽屉：桌面端始终展开，不受 `open` 影响。
 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CircleHelp, LogOut, LucideMonitor, LucideMoon, LucideSun, LucideX } from '@lucide/vue'
import { activeNavPath, navGroupsFor } from '../navigation.js'
import { canSeeMenu } from '../menuMatrix.js'
import { currentUser } from '../auth.js'
import { ROLE_LABELS } from '../terms.js'
import { THEME_DARK, THEME_LIGHT, THEME_SYSTEM } from '../theme.js'

const props = defineProps({
  /** 窄屏抽屉是否打开（桌面端无意义） */
  open: { type: Boolean, default: false },
  /** 当前实际主题（'light' / 'dark'），父组件持有（要订阅系统变化） */
  theme: { type: String, default: 'light' },
  /**
   * 当前主题**偏好**（'system' / 'light' / 'dark'）—— 切换按钮的文案用它。
   *
   * 为什么由父组件传：偏好存在 localStorage，不是响应式的。之前这里直接
   * 调 storedTheme() 算文案，computed 没有响应式依赖 → 只求值一次，
   * 切换之后按钮的 aria-label 一直停在旧值（实测点三次都显示「当前亮色」）。
   */
  themePref: { type: String, default: THEME_SYSTEM },
  loggingOut: { type: Boolean, default: false },
})

const emit = defineEmits(['close', 'help', 'cycle-theme', 'logout'])

const route = useRoute()
const router = useRouter()

const groups = computed(() => {
  const role = currentUser.value?.role
  const isAdmin = Boolean(currentUser.value?.is_admin) || role === 'admin'
  return navGroupsFor((path) => canSeeMenu(role, path, isAdmin))
})

const active = computed(() => activeNavPath(route.path))

function roleLabel(role) {
  return ROLE_LABELS[role] || role || ''
}

const userInitial = computed(() => String(currentUser.value?.name || '').trim().charAt(0) || '·')

const themeLabel = computed(() => {
  // 偏好来自 props（响应式）—— 不是直接读 localStorage。
  // 「跟随系统」这一档还要说清系统现在偏哪边，用 props.theme（实际主题）。
  const cur = props.themePref
  const next = cur === THEME_SYSTEM ? '亮色' : cur === THEME_LIGHT ? '深色' : '跟随系统'
  const state =
    cur === THEME_SYSTEM
      ? `当前跟随系统（${props.theme === THEME_DARK ? '深色' : '亮色'}）`
      : `当前${cur === THEME_LIGHT ? '亮色' : '深色'}`
  return `主题：${state}，点击切换到${next}`
})

function go(path) {
  emit('close')
  router.push(path)
}
</script>

<template>
  <aside
    id="app-sider"
    class="yz-sider"
    :class="{ 'yz-sider--open': open }"
    aria-label="主导航"
  >
    <!-- 品牌区 -->
    <div class="yz-sider__brand">
      <img class="yz-sider__mark" src="/favicon.svg" alt="" width="30" height="30" />
      <span class="yz-sider__brand-text">
        <span class="yz-sider__name">you.zi</span>
        <span class="yz-sider__sub">研发过程管理</span>
      </span>
      <button type="button" class="yz-sider__close" aria-label="关闭导航菜单" @click="emit('close')">
        <LucideX :size="16" aria-hidden="true" />
      </button>
    </div>

    <!-- 导航：分组 + 菜单项 -->
    <nav class="yz-sider__nav" aria-label="主导航菜单">
      <div v-for="group in groups" :key="group.key" class="yz-sider__group">
        <p class="yz-sider__group-title">{{ group.label }}</p>
        <a
          v-for="item in group.items"
          :key="item.path"
          :href="item.path"
          class="yz-nav-item"
          :class="{ 'yz-nav-item--active': active === item.path }"
          :aria-current="active === item.path ? 'page' : undefined"
          :data-nav="item.path"
          @click.prevent="go(item.path)"
        >
          <component :is="item.icon" class="yz-nav-item__icon" :size="16" aria-hidden="true" />
          <span class="yz-nav-item__label">{{ item.label }}</span>
        </a>
      </div>
    </nav>

    <!-- 底部：身份行 + 三个次级操作 -->
    <div class="yz-sider__foot">
      <div v-if="currentUser" class="yz-sider__user">
        <span class="yz-sider__avatar" aria-hidden="true">{{ userInitial }}</span>
        <span class="yz-sider__user-text">
          <span class="yz-sider__user-name">{{ currentUser.name }}</span>
          <!-- 姓名与角色同名时（如管理员本人）不重复写两遍 -->
          <span v-if="roleLabel(currentUser.role) !== currentUser.name" class="yz-sider__user-role">
            {{ roleLabel(currentUser.role) }}
          </span>
        </span>
      </div>
      <div class="yz-sider__actions">
        <button type="button" class="yz-sider__link" @click="emit('help')">
          <CircleHelp :size="14" aria-hidden="true" />
          用法说明
        </button>
        <button
          type="button"
          class="yz-sider__icon-btn yz-sider__theme"
          :aria-label="themeLabel"
          :title="themeLabel"
          @click="emit('cycle-theme')"
        >
          <!-- 三种偏好三种图标：深色=月亮，亮色=太阳，跟随系统=显示器。
               只留图标不写文字：三个操作挤一行会把「退出登录」压成竖排两行。

               用 themePref（偏好）而不是 theme（实际主题）判断：
               偏好是「跟随系统」时实际主题已经被系统解析成 light/dark 了，
               按 theme 判断的话「显示器」这个图标永远轮不到 —— 那一档就少了个可见的区分。 -->
          <LucideMoon v-if="themePref === 'dark'" :size="14" aria-hidden="true" />
          <LucideSun v-else-if="themePref === 'light'" :size="14" aria-hidden="true" />
          <LucideMonitor v-else :size="14" aria-hidden="true" />
        </button>
        <button
          type="button"
          class="yz-sider__link yz-sider__logout"
          :disabled="loggingOut"
          @click="emit('logout')"
        >
          <LogOut :size="14" aria-hidden="true" />
          {{ loggingOut ? '退出中…' : '退出登录' }}
        </button>
      </div>
    </div>
  </aside>
</template>
