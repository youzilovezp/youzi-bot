<template>
  <!-- 新手引导：聚光灯 + 卡片，5 步过一遍主要入口。
       目标元素找不到或不可见（比如窄屏下侧栏收起了）就退回居中卡片，
       文案不丢、流程照走。Esc 关闭，← → 翻页，Tab 只在卡片内循环。 -->
  <Teleport to="body">
    <div v-if="onboardingOpen" class="tour-root">
      <template v-if="spot">
        <div class="tour-scrim" :style="panelTop"></div>
        <div class="tour-scrim" :style="panelBottom"></div>
        <div class="tour-scrim" :style="panelLeft"></div>
        <div class="tour-scrim" :style="panelRight"></div>
        <div class="tour-ring" :style="ringStyle" aria-hidden="true"></div>
      </template>
      <div v-else class="tour-scrim tour-scrim--full"></div>
      <!-- 透明挡板：挡住高亮区里页面的点击，防止引导途中误触 -->
      <div class="tour-guard" aria-hidden="true"></div>

      <section
        ref="cardRef"
        :key="current.key"
        class="tour-card"
        :class="{ 'tour-card--shown': positioned }"
        role="dialog"
        aria-modal="true"
        aria-labelledby="tour-title"
        aria-describedby="tour-body"
        tabindex="-1"
        :style="cardStyle"
      >
        <div class="tour-head">
          <span class="tour-step">第 {{ stepIndex + 1 }} 步，共 {{ steps.length }} 步</span>
          <div class="tour-dots" aria-hidden="true">
            <span
              v-for="(s, i) in steps"
              :key="s.key"
              class="tour-dot"
              :class="{ 'tour-dot--on': i === stepIndex }"
            ></span>
          </div>
        </div>
        <img
          v-if="current.brand"
          class="tour-brand"
          src="/favicon.svg"
          alt=""
          width="40"
          height="40"
        />
        <h3 id="tour-title" class="tour-title">{{ current.title }}</h3>
        <p id="tour-body" class="tour-body">{{ current.body }}</p>
        <div class="tour-actions">
          <button
            v-if="!isLast"
            type="button"
            class="tour-skip"
            @click="finish"
          >
            跳过引导
          </button>
          <span v-else class="tour-skip-spacer" aria-hidden="true"></span>
          <div class="tour-btns">
            <n-button v-if="stepIndex > 0" size="small" quaternary @click="prev">上一步</n-button>
            <n-button size="small" type="primary" @click="next">
              {{ nextLabel }}
            </n-button>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { currentUser } from '../auth.js'
import {
  finishOnboarding,
  onboardingOpen,
} from '../onboarding.js'

const steps = computed(() => {
  const name = String(currentUser.value?.name || '').trim()
  const hello = name ? `${name}，` : ''
  return [
    {
      key: 'welcome',
      target: null,
      placement: 'center',
      brand: true,
      title: '欢迎使用 you.zi',
      body: `${hello}这里把研发过程中的工单、项目、验收和数据都记在一处，什么时候发生了什么，都能查到。花半分钟，带你认一下主要入口。`,
      next: '开始了解',
    },
    {
      key: 'nav',
      target: '.app-sider',
      placement: 'right',
      title: '左边是导航',
      body: '常用的入口都在这里：【看板】处理工单，【项目】看立项和需求，【缺陷管理】登记缺陷，【度量】看完成情况，【通知】里是和你有关的提醒。',
      next: '下一步',
    },
    {
      key: 'page',
      target: '#page-title',
      placement: 'bottom',
      title: '这里是当前页面',
      body: '中间这一块就是干活的地方。比如在看板页，可以在 概览 / 看板 / 表格 三个视图之间切换，点开卡片就能查看和推进工单。',
      next: '下一步',
    },
    {
      key: 'help',
      target: '.sider-foot',
      placement: 'right',
      title: '有不懂的随时查',
      body: '左下角有【用法说明】；想再看一遍或关掉这个引导，去【设置】里的「新手引导」。',
      next: '下一步',
    },
    {
      key: 'done',
      target: null,
      placement: 'center',
      title: '可以开始了',
      body: '这些入口随时都能点开，用两次就熟了。祝你用得顺手。',
      next: '开始使用',
    },
  ]
})

const stepIndex = ref(0)
const current = computed(() => steps.value[stepIndex.value] || steps.value[0])
const isLast = computed(() => stepIndex.value >= steps.value.length - 1)
const nextLabel = computed(() => current.value.next || '下一步')

/** 高亮区（视口坐标，padding 之后）；null 表示没有可高亮的目标，卡片居中 */
const spot = ref(null)
const viewport = ref({ w: 0, h: 0 })
const cardRef = ref(null)
const cardPos = ref({ left: 0, top: 0 })
const positioned = ref(false)

const cardStyle = computed(() => ({
  left: `${cardPos.value.left}px`,
  top: `${cardPos.value.top}px`,
}))

const ringStyle = computed(() => {
  const s = spot.value
  if (!s) return null
  return {
    top: `${s.top}px`,
    left: `${s.left}px`,
    width: `${s.width}px`,
    height: `${s.height}px`,
  }
})

const panelTop = computed(() => {
  const s = spot.value
  if (!s) return null
  return { top: '0px', left: '0px', width: `${viewport.value.w}px`, height: `${s.top}px` }
})

const panelBottom = computed(() => {
  const s = spot.value
  if (!s) return null
  return {
    top: `${s.top + s.height}px`,
    left: '0px',
    width: `${viewport.value.w}px`,
    height: `${Math.max(0, viewport.value.h - s.top - s.height)}px`,
  }
})

const panelLeft = computed(() => {
  const s = spot.value
  if (!s) return null
  return {
    top: `${s.top}px`,
    left: '0px',
    width: `${s.left}px`,
    height: `${s.height}px`,
  }
})

const panelRight = computed(() => {
  const s = spot.value
  if (!s) return null
  return {
    top: `${s.top}px`,
    left: `${s.left + s.width}px`,
    width: `${Math.max(0, viewport.value.w - s.left - s.width)}px`,
    height: `${s.height}px`,
  }
})

const SPOT_PAD = 6
const CARD_GAP = 14
const EDGE = 12

/** 量目标位置 → 摆卡片；窗口尺寸变化、内容滚动时也会重算 */
function measure() {
  const vw = window.innerWidth
  const vh = window.innerHeight
  viewport.value = { w: vw, h: vh }
  const step = current.value
  let rect = null
  if (step.target) {
    const el = document.querySelector(step.target)
    if (el) {
      const r = el.getBoundingClientRect()
      const style = getComputedStyle(el)
      const visible =
        r.width > 0 &&
        r.height > 0 &&
        style.visibility !== 'hidden' &&
        style.display !== 'none' &&
        r.right > 0 &&
        r.bottom > 0 &&
        r.left < vw &&
        r.top < vh
      if (visible) rect = r
    }
  }

  let s = null
  if (rect) {
    const top = Math.max(0, Math.round(rect.top - SPOT_PAD))
    const left = Math.max(0, Math.round(rect.left - SPOT_PAD))
    const right = Math.min(vw, Math.round(rect.right + SPOT_PAD))
    const bottom = Math.min(vh, Math.round(rect.bottom + SPOT_PAD))
    s = {
      top,
      left,
      width: Math.max(0, right - left),
      height: Math.max(0, bottom - top),
      right: Math.min(vw, Math.round(rect.right)),
      bottom: Math.min(vh, Math.round(rect.bottom)),
    }
  }
  spot.value = s

  const card = cardRef.value
  const cw = card ? card.offsetWidth : 340
  const ch = card ? card.offsetHeight : 210
  const placement = s ? step.placement || 'center' : 'center'
  let left = (vw - cw) / 2
  let top = (vh - ch) / 2

  if (s && placement === 'right') {
    left = s.left + s.width + CARD_GAP
    if (left + cw > vw - EDGE) left = s.left - cw - CARD_GAP
    top = s.top + (s.height - ch) / 2
  } else if (s && placement === 'bottom') {
    // 左缘对齐高亮区（而不是居中）：目标如果是窄标题，居中会把卡片推到
    // 左侧导航上挡住菜单，对齐后卡片落在标题下方的内容区里。
    left = s.left
    top = s.bottom + CARD_GAP
    if (top + ch > vh - EDGE) top = s.top - ch - CARD_GAP
    if (top < EDGE) {
      left = (vw - cw) / 2
      top = (vh - ch) / 2
    }
  }
  left = Math.min(Math.max(EDGE, left), Math.max(EDGE, vw - cw - EDGE))
  top = Math.min(Math.max(EDGE, top), Math.max(EDGE, vh - ch - EDGE))
  cardPos.value = { left: Math.round(left), top: Math.round(top) }
}

let previouslyFocused = null

function focusCard() {
  cardRef.value?.focus({ preventScroll: true })
}

async function refresh() {
  if (!onboardingOpen.value) {
    positioned.value = false
    return
  }
  positioned.value = false
  await nextTick()
  measure()
  positioned.value = true
  await nextTick()
  focusCard()
}

function next() {
  if (isLast.value) {
    finish()
    return
  }
  stepIndex.value += 1
}

function prev() {
  if (stepIndex.value > 0) stepIndex.value -= 1
}

function finish() {
  finishOnboarding()
}

function onKeydown(e) {
  if (!onboardingOpen.value) return
  if (e.key === 'Escape') {
    e.preventDefault()
    finish()
    return
  }
  if (e.key === 'ArrowRight') {
    e.preventDefault()
    next()
    return
  }
  if (e.key === 'ArrowLeft') {
    e.preventDefault()
    prev()
    return
  }
  if (e.key === 'Tab') {
    const card = cardRef.value
    if (!card) return
    const focusables = [
      ...card.querySelectorAll(
        'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
      ),
    ]
    if (!focusables.length) {
      e.preventDefault()
      return
    }
    const first = focusables[0]
    const last = focusables[focusables.length - 1]
    const active = document.activeElement
    if (e.shiftKey) {
      if (active === first || !card.contains(active)) {
        e.preventDefault()
        last.focus()
      }
    } else if (active === last || !card.contains(active)) {
      e.preventDefault()
      first.focus()
    }
  }
}

function bindListeners(on) {
  const fn = on ? 'addEventListener' : 'removeEventListener'
  window[fn]('keydown', onKeydown, true)
  window[fn]('resize', measure)
  window[fn]('scroll', measure, true)
}

watch(onboardingOpen, (open) => {
  if (open) {
    stepIndex.value = 0
    previouslyFocused = document.activeElement
    bindListeners(true)
  } else {
    bindListeners(false)
    spot.value = null
    positioned.value = false
    const el = previouslyFocused
    previouslyFocused = null
    el?.focus?.({ preventScroll: true })
  }
  refresh()
})

watch(stepIndex, () => {
  if (onboardingOpen.value) refresh()
})
</script>

<style scoped>
.tour-root {
  position: fixed;
  inset: 0;
  z-index: 2000;
}

/* 遮罩四块围着高亮区，颜色走 token，不在这儿写死色值 */
.tour-scrim {
  position: fixed;
  background: var(--pm-overlay);
}

.tour-scrim--full {
  inset: 0;
}

.tour-guard {
  position: fixed;
  inset: 0;
}

.tour-ring {
  position: fixed;
  border: 2px solid var(--pm-accent);
  border-radius: var(--pm-radius-lg);
  box-shadow: var(--pm-shadow-focus);
  pointer-events: none;
  transition: top var(--pm-dur-slow) var(--pm-ease),
    left var(--pm-dur-slow) var(--pm-ease),
    width var(--pm-dur-slow) var(--pm-ease),
    height var(--pm-dur-slow) var(--pm-ease);
}

.tour-card {
  position: fixed;
  width: min(360px, calc(100vw - 24px));
  max-height: calc(100vh - 24px);
  overflow: auto;
  padding: var(--pm-gap-18) var(--pm-gap-20) var(--pm-gap-16);
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  box-shadow: var(--pm-shadow-popover);
  opacity: 0;
  animation: tour-card-in 180ms var(--pm-ease) both;
  transition: opacity var(--pm-dur) var(--pm-ease);
}

.tour-card--shown {
  opacity: 1;
}

.tour-card:focus {
  outline: none;
}

@keyframes tour-card-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

.tour-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-10);
}

.tour-step {
  font-size: var(--pm-text-micro);
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--pm-ink-ghost);
}

.tour-dots {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-6);
}

.tour-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--pm-line-strong);
}

.tour-dot--on {
  width: 16px;
  background: var(--pm-accent);
  transition: width var(--pm-dur-slow) var(--pm-ease),
    background-color var(--pm-dur-slow) var(--pm-ease);
}

.tour-brand {
  display: block;
  margin-bottom: var(--pm-gap-10);
  border-radius: var(--pm-radius-lg);
}

.tour-title {
  margin: 0 0 var(--pm-gap-8);
  font-size: var(--pm-text-card-title);
  font-weight: 600;
  color: var(--pm-ink);
}

.tour-body {
  margin: 0;
  font-size: var(--pm-text-body);
  line-height: 1.65;
  color: var(--pm-ink-soft);
}

.tour-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--pm-gap-10);
  margin-top: var(--pm-gap-16);
}

.tour-skip {
  padding: 4px 2px;
  border: 0;
  border-radius: var(--pm-radius);
  background: none;
  font: inherit;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  cursor: pointer;
}

.tour-skip:hover {
  color: var(--pm-ink);
}

.tour-skip:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}

.tour-skip-spacer {
  display: inline-block;
  width: 1px;
}

.tour-btns {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
</style>
