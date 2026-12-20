<template>
  <n-config-provider :theme-overrides="themeOverrides">
    <n-message-provider>
      <n-dialog-provider>
        <!-- 把 provider 句柄绑到 feedback.js，任何地方 import 即用 -->
        <FeedbackBridge />
        <a class="skip-link" href="#main-content" @click.prevent="focusMain">
          跳到主内容
        </a>
        <n-layout has-sider style="height: 100vh">
          <!-- 登录页不显示侧边导航：未登录时菜单无可去之处 -->
          <n-layout-sider v-if="!isPublic" width="200" bordered>
            <div class="brand">
              <img class="brand-mark" src="/favicon.svg" alt="" width="22" height="22" />
              <span class="brand-name">you.zi</span>
              <span class="brand-sub">研发过程管理</span>
            </div>
            <n-menu
              :options="menuOptions"
              :value="activeKey"
              aria-label="主导航"
              @update:value="onMenu"
            />
            <!-- 统一帮助入口：口径说明不在页面顶部占位，只在这里按需打开 -->
            <div class="sider-help">
              <button type="button" class="help-link" @click="helpOpen = true">
                口径说明
              </button>
            </div>
          </n-layout-sider>
          <n-layout-content
            data-scroll-container
            content-style="padding: 16px; overflow: auto"
          >
            <!-- aria-labelledby 指向各视图的页面标题（id="page-title"）：
                 路由切换后焦点被移到这里，读屏要能报出「这是哪一页」，
                 光有一个空的 <main> 是没有名字的。 -->
            <main
              id="main-content"
              data-main
              tabindex="-1"
              class="main-content"
              aria-labelledby="page-title"
            >
              <router-view />
            </main>
          </n-layout-content>
        </n-layout>
        <HelpModal v-model:show="helpOpen" />
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup>
/**
 * 主导航：两组。
 *   业务 —— 项目 / 验收轮次 / 快速跟进工单（日常评审链）
 *   管理 —— 度量 / 纠错(lead) / 通知 / 人员 / 设置
 * 两个业务入口用**实体名**（验收轮次 / 快速跟进工单），不是动作词或模糊词：
 * 原来「验收」像在说一个动作、「快速跟进」看不出跟的是什么（A1）。
 * 注：验收入口聚合在项目详情里，这里保留独立入口便于「待我验收」筛选。
 */
import { computed, defineComponent, h, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMessage, useDialog } from 'naive-ui'
import { bindFeedback } from './feedback.js'
import { currentUser } from './auth.js'
import { planeThemeOverrides } from './planeTheme.js'
import HelpModal from './components/HelpModal.vue'

const route = useRoute()
const router = useRouter()

/** 口径说明弹窗（统一帮助入口；侧栏底部按钮打开） */
const helpOpen = ref(false)

/** Plane 主题：把画布的值灌进 naive-ui 组件 */
const themeOverrides = planeThemeOverrides()

/** 登录页等公开页面：不画侧边导航 */
const isPublic = computed(() => Boolean(route.meta?.public))

const menuOptions = computed(() => {
  // 两组：业务（日常干活走的那条评审链）/ 管理（口径、配置与账号）。
  // 原来 7/8 项同权重平铺，「验收」「快速跟进」两个相邻环节没有任何分组线索，
  // 「度量/通知/人员/设置」这组系统管理项也混在业务项里（A1）。
  // 组名用 n-menu 的 group 型选项渲染（画布 .caption 的 12px 说明体）。
  const business = [
    { label: '项目', key: '/projects' },
    { label: '验收轮次', key: '/acceptance' },
    { label: '快速跟进工单', key: '/follow-ups' },
  ]
  const manage = [{ label: '度量', key: '/metrics' }]
  // 纠错是 lead 专属：非 lead 连菜单入口都不该看到
  if (currentUser.value?.role === 'lead') {
    manage.push({ label: '纠错', key: '/corrections' })
  }
  manage.push(
    { label: '通知', key: '/notifications' },
    { label: '人员', key: '/users' },
    { label: '设置', key: '/settings' },
  )
  return [
    { type: 'group', key: 'group-business', label: '业务', children: business },
    { type: 'group', key: 'group-manage', label: '管理', children: manage },
  ]
})

const activeKey = computed(() => {
  const p = route.path
  if (p.startsWith('/projects')) return '/projects'
  if (p.startsWith('/acceptance')) return '/acceptance'
  if (p.startsWith('/follow-ups')) return '/follow-ups'
  if (p.startsWith('/metrics')) return '/metrics'
  if (p.startsWith('/corrections')) return '/corrections'
  if (p.startsWith('/notifications')) return '/notifications'
  if (p.startsWith('/users')) return '/users'
  if (p.startsWith('/settings')) return '/settings'
  // 没有匹配项（catch-all 的 404 页）：返回 undefined，不高亮任何一项。
  // 之前兜底 return '/settings'：坏链接/过期书签打开时，侧栏会高亮「设置」，
  // 把用户引到一个跟当前地址无关的页面（A4）。
  return undefined
})

function onMenu(key) {
  router.push(key)
}

function focusMain() {
  document.querySelector('main[data-main]')?.focus()
}

/** 在 provider 之内挂一次，把 message/dialog 句柄交给非组件代码用 */
const FeedbackBridge = defineComponent({
  name: 'FeedbackBridge',
  setup() {
    bindFeedback({ message: useMessage(), dialog: useDialog() })
    return () => null
  },
})

// 路由切换后把标题改成「页面名 · you.zi 研发过程管理」，用户和读屏都能确认自己在哪
watch(
  () => route.meta?.title,
  (title) => {
    const base = 'you.zi 研发过程管理'
    document.title = title ? `${title} · ${base}` : base
  },
  { immediate: true }
)
</script>

<style>
.brand {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: var(--pm-gap-12) var(--pm-gap-14);
  border-bottom: 1px solid var(--pm-line);
}
.brand-mark {
  border-radius: 5px;
  flex: none;
}
.brand-name {
  font-weight: 600;
  letter-spacing: 0.01em;
}
.brand-sub {
  margin-left: auto;
  font-size: 0.6875rem;
  color: var(--pm-ink-ghost);
  white-space: nowrap;
}
/* 侧栏分组标题（业务 / 管理）：画布 .caption —— 12/14、450、--pm-ink-ghost */
.n-menu-item-group-title {
  font-size: var(--pm-text-caption);
  line-height: 1.4;
  color: var(--pm-ink-ghost);
  padding-top: var(--pm-gap-8);
  padding-bottom: var(--pm-gap-4);
}
/* 统一帮助入口：侧栏底部的小字按钮（键盘可达，focus-visible 有可见焦点环） */
.sider-help {
  padding: var(--pm-gap-8) var(--pm-gap-14);
}
.help-link {
  padding: var(--pm-gap-4) 0;
  background: none;
  border: 0;
  font: inherit;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-faint);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.help-link:hover {
  color: var(--pm-ink);
}
.help-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.main-content {
  /* 焦点落点必须看得见（WCAG 2.4.7）。
   *
   * 路由切换后焦点会被移到 <main>，它带着 tabindex="-1"，
   * 所以 outline:none 会让焦点落点完全看不见 —— 键盘用户不知道自己在哪。
   *
   * 但 :focus-visible 只在键盘操作时出现：鼠标点进来不显示焦点框
   * （那会很吵）。 */
  outline: none;
}
.main-content:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: -2px;
}
/* 说明文字：降到 caption 档（12px）。
 * 原来 13px 与正文同档，读不出哪句是说明、哪句是内容（D3 判级：
 * 说明永远是次要文字，不该抢正文的份量）。 */
.note {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  margin-bottom: var(--pm-gap-8);
}
</style>
