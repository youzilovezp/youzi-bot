<template>
  <!-- 处理记录：跨纠错链，服务端已按链返回。
       时间线用 <ol> + 小圆点自己画（不用组件库的 timeline）：
       这份数据每一行的结构都一样（一句动作 + 可选原因 + 谁在什么时候），
       组件库的 timeline 要为它配一堆 props，省不下多少代码。 -->
  <section class="fu-timeline" aria-labelledby="fu-timeline-title">
    <h3 id="fu-timeline-title" class="fu-section-title">处理记录</h3>
    <p v-if="loading" class="fu-muted">加载中…</p>
    <p v-else-if="!events.length" class="fu-muted">暂无处理记录</p>
    <ol v-else class="fu-events">
      <li v-for="ev in displayEvents" :key="ev.id" class="fu-event">
        <span
          class="yz-dot fu-event-dot"
          :class="{
            'fu-event-dot--danger': ev.type === '复验不通过',
            'fu-event-dot--pending': ev.type === '纠错' || ev.type === '撤销',
          }"
          aria-hidden="true"
        />
        <span class="fu-event-main">
          <span class="fu-event-line">
            <span class="fu-event-text">{{ ev.view.title }}</span>
          </span>
          <p v-if="ev.view.detail" class="fu-event-detail">{{ ev.view.detail }}</p>
          <span class="fu-event-meta">
            <span v-if="ev.actor_name">{{ ev.actor_name }}</span>
            <span class="tabular-nums">{{ formatDateTime(ev.at) }}</span>
          </span>
        </span>
      </li>
    </ol>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { formatDateTime } from '../../utils/format.js'
import { eventView } from './eventView.js'

const props = defineProps({
  events: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
})

/** 每条事件带上一句看得懂的话（service 层的 type 是内部叫法） */
const displayEvents = computed(() =>
  props.events.map((ev) => ({ ...ev, view: eventView(ev) }))
)
</script>

<style scoped>
.fu-section-title {
  margin: 0 0 0.625rem;
  font-size: var(--yz-text-body);
  line-height: 20px;
  font-weight: 600;
  color: var(--yz-ink);
}

.fu-events {
  list-style: none;
  margin: 0;
  padding: 0;
  border-top: 1px solid var(--yz-line);
}

.fu-event {
  display: flex;
  align-items: flex-start;
  gap: 0.625rem;
  padding: 10px 2px;
  border-bottom: 1px solid var(--yz-line);
  font-size: var(--yz-text-body);
  line-height: 20px;
}

/* 小圆点由 .yz-dot 给底色，这里只管尺寸与「不是本列默认色」的那两档 */
.fu-event-dot {
  width: 7px;
  height: 7px;
  margin-top: 6px;
  background: var(--yz-accent);
}
.fu-event-dot--danger {
  background: var(--yz-state-danger);
}
.fu-event-dot--pending {
  background: var(--yz-state-pending);
}

.fu-event-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.fu-event-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
  min-width: 0;
}

.fu-event-text {
  font-weight: 500;
  color: var(--yz-ink);
  word-break: break-word;
}

.fu-event-detail {
  margin: 0;
  font-size: var(--yz-text-caption);
  line-height: 1.5;
  color: var(--yz-ink-soft);
  word-break: break-word;
}

.fu-event-meta {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
  line-height: 1.5;
}

.fu-muted {
  font-size: var(--yz-text-caption);
  line-height: 20px;
  color: var(--yz-ink-ghost);
  margin: 0;
}
</style>
