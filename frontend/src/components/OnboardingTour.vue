<template>
  <!-- 新手引导：四步讲清「这件事在系统里怎么流转」。
       第 1 步给全局模型（流程图），第 2 步给工单四态流转，
       第 3 步按当前登录者的角色给任务清单，第 4 步聚光到侧栏入口。

       前三步是居中卡片（信息量大，聚光会打断阅读），第 4 步才定位到侧栏。
       目标元素找不到就退回居中卡片，文案不丢、流程照走。
       Esc 关闭，← → 翻页，Tab 只在卡片内循环。 -->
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
        :class="[
          `tour-card--${current.kind}`,
          { 'tour-card--shown': positioned },
        ]"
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

        <!-- 第 1 步：全局模型 -->
        <template v-if="current.kind === 'model'">
          <div class="tour-title-row">
            <img class="tour-brand" src="/favicon.svg" alt="" width="36" height="36" />
            <h3 id="tour-title" class="tour-title">一件事在 you.zi 里怎么走</h3>
          </div>
          <p id="tour-body" class="tour-body">
            下面是全局模型。先有项目，项目里有需求；指派给研发之后，研发做完提交验收，
            测试给结论。日常问题走另一条线：快速跟进工单。度量页的数字都是从这些记录算出来的。
          </p>
          <ol class="tour-model">
            <li v-for="(s, i) in flowStages" :key="s.id" class="tour-model__item">
              <span class="tour-model__idx" aria-hidden="true">{{ i + 1 }}</span>
              <div class="tour-model__text">
                <div class="tour-model__head">
                  <span class="tour-model__label">{{ s.label }}</span>
                  <span class="tour-model__role">{{ s.role }}</span>
                </div>
                <p class="tour-model__detail">{{ s.detail }}</p>
              </div>
            </li>
          </ol>
          <p class="tour-foot-note">
            两条线会交叉：验收打回的问题，会变成研发要处理的一张工单。
          </p>
        </template>

        <!-- 第 2 步：工单流转 -->
        <template v-else-if="current.kind === 'followup'">
          <h3 id="tour-title" class="tour-title">一张工单怎么流转</h3>
          <p id="tour-body" class="tour-body">
            日常、线上、客户那边发现的问题都在看板上跟进。卡片从一个状态推到下一个状态，
            每一步都有明确的人来做。
          </p>
          <ol class="tour-states">
            <li v-for="(s, i) in followUpFlow" :key="s.status" class="tour-state">
              <div class="tour-state__rail" aria-hidden="true">
                <span class="tour-state__dot" :class="`tour-state__dot--${i}`"></span>
                <span v-if="i < followUpFlow.length - 1" class="tour-state__line"></span>
              </div>
              <div class="tour-state__body">
                <div class="tour-state__head">
                  <span class="tour-state__name">{{ s.status }}</span>
                  <span class="tour-state__owner">{{ s.owner }}</span>
                </div>
                <p class="tour-state__action">{{ s.action }}</p>
                <p class="tour-state__note">{{ s.note }}</p>
              </div>
            </li>
          </ol>
          <p class="tour-foot-note">
            不通过会退回「处理中」，重新提交复验；已关闭是终态，不能再改。
          </p>
        </template>

        <!-- 第 3 步：你的角色 -->
        <template v-else-if="current.kind === 'role'">
          <div class="tour-title-row">
            <span class="tour-role-badge" :class="`tour-role-badge--${roleKey}`">
              {{ roleContent.label }}
            </span>
            <h3 id="tour-title" class="tour-title">你要做的事</h3>
          </div>
          <p id="tour-body" class="tour-body">{{ roleContent.summary }}</p>
          <ul class="tour-tasks">
            <li v-for="(t, i) in roleContent.tasks" :key="i" class="tour-task">
              <span class="tour-task__mark" aria-hidden="true"></span>
              <span class="tour-task__text">{{ t.text }}</span>
              <span class="tour-task__where">{{ t.where }}</span>
            </li>
          </ul>
          <p class="tour-foot-note">{{ roleContent.note }}</p>
        </template>

        <!-- 第 4 步：入口 -->
        <template v-else>
          <h3 id="tour-title" class="tour-title">这些活在哪儿干</h3>
          <p id="tour-body" class="tour-body">
            <template v-if="entries.length">
              左侧按「业务 / 管理」分了两组入口。下面是这个角色
              <strong>要先用的几个</strong> —— 其余的在左下角【用法说明】里都有。
            </template>
            <template v-else>
              左侧按「业务 / 管理」分了两组入口。具体某个入口在干嘛，
              看左下角【用法说明】。
            </template>
          </p>
          <ul v-if="entries.length" class="tour-entries">
            <li v-for="e in entries" :key="e.path" class="tour-entry">
              <span class="tour-entry__label">{{ e.label }}</span>
              <span class="tour-entry__note">{{ e.note }}</span>
            </li>
          </ul>
          <p class="tour-foot-note">
            记不清某个入口时，左下角有【用法说明】；想再看一遍，去【设置】里的「新手引导」。
          </p>
        </template>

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
            <YzButton v-if="stepIndex > 0" variant="ghost" @click="prev">上一步</YzButton>
            <YzButton variant="primary" @click="next">
              {{ nextLabel }}
            </YzButton>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import YzButton from './ui/YzButton.vue'
import { currentUser } from '../auth.js'
import {
  finishOnboarding,
  onboardingOpen,
} from '../onboarding.js'
import {
  FOLLOW_UP_FLOW,
  FLOW_STAGES,
  SIDER_TARGET,
  entriesFor,
  roleTask,
} from '../onboardingFlow.js'

const roleKey = computed(() => String(currentUser.value?.role || '').trim())
const roleContent = computed(() => roleTask(roleKey.value))
const flowStages = FLOW_STAGES
const followUpFlow = FOLLOW_UP_FLOW
const entries = computed(() => entriesFor(roleKey.value))
/** 第 4 步聚光的目标：该角色第一个入口对应的导航项 */
const entryTarget = computed(() => {
  const first = entries.value[0]
  return first ? `[data-nav="${first.path}"]` : SIDER_TARGET
})

const steps = computed(() => {
  const name = String(currentUser.value?.name || '').trim()
  const hello = name ? `${name}，` : ''
  return [
    {
      key: 'model',
      kind: 'model',
      target: null,
      placement: 'center',
      title: '一件事在 you.zi 里怎么走',
      body: `${hello}先看全局模型，再看你这个角色要干什么，一共四步。`,
      next: '看工单流转',
    },
    {
      key: 'followup',
      kind: 'followup',
      target: null,
      placement: 'center',
      title: '一张工单怎么流转',
      body: '四个状态，每一步都有明确的人来做。',
      next: '看我要做什么',
    },
    {
      key: 'role',
      kind: 'role',
      target: null,
      placement: 'center',
      title: '你要做的事',
      body: '按你的角色列的。',
      next: '看入口',
    },
    {
      key: 'entry',
      kind: 'entry',
      // 聚光到该角色第一个入口的导航项，而不是整块导航区：
      // 整块聚光时卡片只能贴在侧栏外沿，会压住导航；聚光到一项就放得开。
      target: entryTarget.value,
      placement: 'right',
      title: '这些活在哪儿干',
      body: '你的入口在左边这一列。',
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
  const cw = card ? card.offsetWidth : 380
  const ch = card ? card.offsetHeight : 320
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
  background: var(--yz-overlay);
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
  border: 2px solid var(--yz-accent);
  border-radius: var(--yz-radius-control);
  box-shadow: var(--yz-shadow-focus);
  pointer-events: none;
  transition: top var(--yz-dur-slow) var(--yz-ease),
    left var(--yz-dur-slow) var(--yz-ease),
    width var(--yz-dur-slow) var(--yz-ease),
    height var(--yz-dur-slow) var(--yz-ease);
}

.tour-card {
  position: fixed;
  width: min(360px, calc(100vw - 24px));
  max-height: calc(100vh - 24px);
  overflow: auto;
  padding: 1.125rem 1.25rem 1rem;
  background: var(--yz-card);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  box-shadow: var(--yz-shadow-popover);
  opacity: 0;
  animation: tour-card-in 180ms var(--yz-ease) both;
  transition: opacity var(--yz-dur) var(--yz-ease);
}

/* 前三步信息量大，卡片放宽 —— 流程图与清单挤在 360px 里读不下去 */
.tour-card--model,
.tour-card--followup,
.tour-card--role {
  width: min(30rem, calc(100vw - 24px));
}

.tour-card--shown {
  opacity: 1;
}

/* 卡片被程序化聚焦时会带上全局的 focus-visible 环（2px 品牌蓝）——
   卡片本身就是当前焦点所在，环是多余的。焦点可达性靠卡片内的按钮
   各自带焦点环保证（Tab 在卡片内循环）。 */
.tour-card:focus-visible {
  outline: none;
}

.tour-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.625rem;
}

.tour-step {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  letter-spacing: 0.02em;
}

.tour-dots {
  display: flex;
  gap: 0.25rem;
}

.tour-dot {
  width: 0.375rem;
  height: 0.375rem;
  border-radius: 50%;
  background: var(--yz-line-strong);
  transition: background var(--yz-dur) var(--yz-ease),
    width var(--yz-dur) var(--yz-ease);
}

.tour-dot--on {
  width: 1rem;
  border-radius: 999px;
  background: var(--yz-accent);
}

.tour-title-row {
  display: flex;
  align-items: center;
  gap: 0.625rem;
}

.tour-brand {
  width: 2.25rem;
  height: 2.25rem;
  border-radius: var(--yz-radius-control);
  flex: none;
}

.tour-title {
  margin: 0;
  font-size: var(--yz-text-card-title);
  font-weight: 650;
  color: var(--yz-ink);
  letter-spacing: -0.01em;
}

.tour-body {
  margin: 0.375rem 0 0;
  font-size: var(--yz-text-body);
  color: var(--yz-ink-soft);
  line-height: 1.6;
}

/* ---- 第 1 步：全局模型 ---- */

.tour-model {
  list-style: none;
  margin: 0.875rem 0 0;
  padding: 0;
  display: grid;
  gap: 0.125rem;
}

/* 每一项左侧一条竖线串起来 —— 读起来是「一条流程」而不是六个独立条目 */
.tour-model__item {
  position: relative;
  display: flex;
  gap: 0.625rem;
  padding: 0.5rem 0 0.5rem 0.125rem;
}

.tour-model__item::before {
  content: '';
  position: absolute;
  left: 0.6875rem;
  top: 1.5rem;
  bottom: -0.125rem;
  width: 1px;
  background: var(--yz-line);
}

.tour-model__item:last-child::before {
  display: none;
}

.tour-model__idx {
  position: relative;
  z-index: 1;
  flex: none;
  width: 1.25rem;
  height: 1.25rem;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
  font-size: var(--yz-text-caption);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.tour-model__text {
  min-width: 0;
}

.tour-model__head {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.tour-model__label {
  font-size: var(--yz-text-body);
  font-weight: 650;
  color: var(--yz-ink);
}

.tour-model__role {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  padding: 0.0625rem 0.375rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-panel);
}

.tour-model__detail {
  margin: 0.0625rem 0 0;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
  line-height: 1.5;
}

/* ---- 第 2 步：工单四态 ---- */

.tour-states {
  list-style: none;
  margin: 0.875rem 0 0;
  padding: 0;
}

.tour-state {
  display: flex;
  gap: 0.75rem;
}

.tour-state__rail {
  position: relative;
  flex: none;
  width: 0.875rem;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.tour-state__dot {
  width: 0.625rem;
  height: 0.625rem;
  border-radius: 50%;
  margin-top: 0.3125rem;
  background: var(--yz-line-strong);
  box-shadow: 0 0 0 3px var(--yz-card);
}

/* 四个状态用四个品牌色，和看板列的序号徽章同一套语言 */
.tour-state__dot--0 {
  background: var(--yz-state-idle);
}

.tour-state__dot--1 {
  background: var(--yz-state-active);
}

.tour-state__dot--2 {
  background: var(--yz-state-pending);
}

.tour-state__dot--3 {
  background: var(--yz-state-done);
}

.tour-state__line {
  flex: 1;
  width: 1px;
  margin: 0.1875rem 0;
  background: var(--yz-line);
}

.tour-state__body {
  padding-bottom: 0.75rem;
  min-width: 0;
}

.tour-state__head {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}

.tour-state__name {
  font-size: var(--yz-text-body);
  font-weight: 650;
  color: var(--yz-ink);
}

.tour-state__owner {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  padding: 0.0625rem 0.375rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-panel);
}

.tour-state__action {
  margin: 0.0625rem 0 0;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
  line-height: 1.5;
}

.tour-state__note {
  margin: 0.0625rem 0 0;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}

/* ---- 第 3 步：角色任务 ---- */

.tour-role-badge {
  flex: none;
  padding: 0.1875rem 0.5rem;
  border-radius: var(--yz-radius-pill);
  font-size: var(--yz-text-caption);
  font-weight: 650;
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
}

/* 四角色各自的颜色，和它们在导航里的强调色呼应 */
.tour-role-badge--dev {
  background: var(--yz-pill-active-bg);
  color: var(--yz-pill-active-fg);
}

.tour-role-badge--qa {
  background: var(--yz-pill-pending-bg);
  color: var(--yz-pill-pending-fg);
}

.tour-role-badge--product {
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
}

.tour-role-badge--admin {
  background: var(--yz-pill-done-bg);
  color: var(--yz-pill-done-fg);
}

.tour-tasks {
  list-style: none;
  margin: 0.875rem 0 0;
  padding: 0;
  display: grid;
  gap: 0.5rem;
}

.tour-task {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}

.tour-task__mark {
  flex: none;
  width: 0.375rem;
  height: 0.375rem;
  border-radius: 50%;
  background: var(--yz-accent);
  transform: translateY(-0.125rem);
}

.tour-task__text {
  flex: 1;
  min-width: 0;
  font-size: var(--yz-text-body);
  color: var(--yz-ink);
  line-height: 1.5;
}

.tour-task__where {
  flex: none;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  padding: 0.0625rem 0.375rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-panel);
}

/* ---- 第 4 步：入口 ---- */

.tour-entries {
  list-style: none;
  margin: 0.875rem 0 0;
  padding: 0;
  display: grid;
  gap: 0.375rem;
}

.tour-entry {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  padding: 0.4375rem 0.625rem;
  border-radius: var(--yz-radius-control);
  background: var(--yz-panel);
}

.tour-entry__label {
  font-size: var(--yz-text-body);
  font-weight: 650;
  color: var(--yz-ink);
}

.tour-entry__note {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}

.tour-foot-note {
  margin: 0.875rem 0 0;
  padding-top: 0.625rem;
  border-top: 1px solid var(--yz-line);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  line-height: 1.55;
}

.tour-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-top: 1rem;
}

.tour-skip {
  border: 0;
  background: none;
  padding: 0;
  font: inherit;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  cursor: pointer;
  transition: color var(--yz-dur) var(--yz-ease);
}

.tour-skip:hover {
  color: var(--yz-ink);
}

.tour-skip:focus-visible {
}

.tour-skip-spacer {
  display: block;
}

.tour-btns {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-left: auto;
}

@keyframes tour-card-in {
  from {
    opacity: 0;
    transform: translateY(0.5rem) scale(0.98);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .tour-card {
    animation: none;
  }
}
</style>
