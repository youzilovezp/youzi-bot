<template>
  <!-- 统计视图：板栗看板的第四页。数的是当前看板范围（单个项目或全部）的工单，
       口径与 /metrics 页完全一致 —— 用的是同一个接口 /api/metrics/tasks，
       不另算一套百分比（两处数字不一样就没法信）。 -->
  <section class="bl-stats-view" aria-label="看板统计">
    <div class="bl-stats-bar">
      <n-select
        v-model:value="days"
        :options="dayOptions"
        size="small"
        class="bl-stats-days"
        aria-label="趋势区间"
        @update:value="load"
      />
      <span class="bl-hint">只数当前看板范围（{{ scopeLabel }}）的工单，不做项目排名</span>
      <span class="bl-tools-spacer"></span>
      <n-button size="small" :loading="loading" @click="load">刷新</n-button>
    </div>

    <div v-if="error" class="bl-error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <template v-else>
      <div class="bl-stat-grid">
        <div class="bl-stat">
          <div class="bl-stat-label">任务总数</div>
          <div class="bl-stat-value tabular-nums">{{ stats.total }}</div>
          <div class="bl-hint">未完成 {{ stats.open }} 条</div>
        </div>
        <div class="bl-stat">
          <div class="bl-stat-label">已完成</div>
          <div class="bl-stat-value tabular-nums">{{ stats.closed }}</div>
          <div class="bl-hint">
            完成率 {{ stats.completion_rate == null ? '—' : percent(stats.completion_rate) }}
          </div>
        </div>
        <div class="bl-stat" :class="{ 'bl-stat--risk': stats.due_soon > 0 }">
          <div class="bl-stat-label">未来 1 天内到期</div>
          <div class="bl-stat-value tabular-nums">{{ stats.due_soon }}</div>
          <div class="bl-hint">未完成且有截止日期</div>
        </div>
        <div class="bl-stat" :class="{ 'bl-stat--danger': stats.overdue > 0 }">
          <div class="bl-stat-label">已逾期</div>
          <div class="bl-stat-value tabular-nums">{{ stats.overdue }}</div>
          <div class="bl-hint">未完成且过了截止日期</div>
        </div>
      </div>

      <p v-if="stats.no_due > 0" class="bl-hint bl-due-note">
        还有 <b class="tabular-nums">{{ stats.no_due }}</b> 条未完成工单没定截止日期 ——
        它们不进「到期」也不进「逾期」，上面那两格只说明「定了日期的那些」。
      </p>

      <div class="bl-stats-grid">
        <section class="bl-card">
          <h4 class="bl-stats-title">任务完成情况</h4>
          <ul class="bl-bar-list">
            <li v-for="row in statusRows" :key="row.label" class="bl-bar-row">
              <span class="bl-bar-label">{{ row.label }}</span>
              <span class="bl-bar-track" aria-hidden="true">
                <span class="bl-bar-fill" :style="{ width: `${row.pct}%` }"></span>
              </span>
              <span class="bl-bar-count tabular-nums">{{ row.count }}</span>
            </li>
          </ul>
        </section>

        <section class="bl-card">
          <h4 class="bl-stats-title">各列表未完成统计</h4>
          <ul class="bl-bar-list">
            <li v-for="s in stats.by_status" :key="s.status" class="bl-bar-row">
              <span class="bl-bar-label">{{ s.status }}</span>
              <span class="bl-bar-track" aria-hidden="true">
                <span class="bl-bar-fill" :style="{ width: `${openPct(s.count)}%` }"></span>
              </span>
              <span class="bl-bar-count tabular-nums">{{ s.count }}</span>
            </li>
          </ul>
          <p v-if="!stats.by_status.length" class="bl-hint">还没有未完成的工单。</p>
        </section>
      </div>

      <section class="bl-card bl-trend-card">
        <h4 class="bl-stats-title">
          近 {{ days }} 日累积完成趋势
          <span class="bl-hint">折线=累积已完成，柱=当天完成</span>
        </h4>
        <div v-if="!trend.length" class="bl-hint">还没有数据。</div>
        <svg
          v-else
          class="bl-trend"
          :viewBox="`0 0 ${CHART_W} ${CHART_H}`"
          role="img"
          :aria-label="`近 ${days} 日累积完成趋势图`"
        >
          <line
            v-for="(g, i) in gridLines"
            :key="`g${i}`"
            :x1="PAD_L"
            :x2="CHART_W - PAD_R"
            :y1="g.y"
            :y2="g.y"
            class="bl-trend-grid"
          />
          <rect
            v-for="(p, i) in points"
            :key="`b${i}`"
            :x="p.x - BAR_W / 2"
            :y="CHART_H - PAD_B - p.barH"
            :width="BAR_W"
            :height="p.barH"
            class="bl-trend-bar"
          />
          <polyline :points="linePoints" class="bl-trend-line" />
          <circle
            v-for="(p, i) in points"
            :key="`c${i}`"
            :cx="p.x"
            :cy="p.y"
            r="2.6"
            class="bl-trend-dot"
          />
        </svg>
        <div v-if="trend.length" class="bl-trend-legend">
          <span>累积已完成：<b class="tabular-nums">{{ lastCumulative }}</b></span>
          <span>区间内新增：<b class="tabular-nums">{{ sumCreated }}</b></span>
          <span>区间内完成：<b class="tabular-nums">{{ sumClosed }}</b></span>
        </div>
      </section>

      <section class="bl-card bl-member-card">
        <h4 class="bl-stats-title">各成员任务统计</h4>
        <p v-if="!stats.by_assignee.length" class="bl-hint">还没有工单。</p>
        <table v-else class="bl-table">
          <thead>
            <tr>
              <th scope="col">成员</th>
              <th scope="col" class="bl-num">任务总数</th>
              <th scope="col" class="bl-num">已完成</th>
              <th scope="col" class="bl-num">未完成</th>
              <th scope="col" class="bl-num">已逾期</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in stats.by_assignee" :key="m.user_id || 'none'">
              <td>{{ m.name }}</td>
              <td class="bl-num tabular-nums">{{ m.total }}</td>
              <td class="bl-num tabular-nums">{{ m.closed }}</td>
              <td class="bl-num tabular-nums">{{ m.open }}</td>
              <td class="bl-num tabular-nums" :class="{ 'bl-num--danger': m.overdue > 0 }">
                {{ m.overdue }}
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import api from '../../api/index.js'
import { errorText } from '../../feedback.js'

const props = defineProps({
  /** 看板范围：项目 id；空串 = 全部项目（跨项目） */
  projectId: { type: String, default: '' },
  scopeLabel: { type: String, default: '全部项目' },
})

const days = ref(7)
const dayOptions = [
  { label: '近 7 日', value: 7 },
  { label: '近 14 日', value: 14 },
  { label: '近 30 日', value: 30 },
]
const loading = ref(false)
const error = ref(null)
const stats = ref({
  total: 0,
  closed: 0,
  open: 0,
  due_soon: 0,
  overdue: 0,
  no_due: 0,
  completion_rate: null,
  by_status: [],
  trend: [],
  by_assignee: [],
})

const CHART_W = 560
const CHART_H = 150
const PAD_L = 8
const PAD_R = 8
const PAD_T = 8
const PAD_B = 8
const BAR_W = 12
const plotH = CHART_H - PAD_T - PAD_B
const plotW = CHART_W - PAD_L - PAD_R

function percent(v) {
  return `${Math.round(v * 100)}%`
}

const statusRows = computed(() => {
  const t = stats.value.total
  const rows = (stats.value.by_status || []).map((s) => ({
    label: s.status,
    count: s.count,
    pct: t ? Math.round((s.count / t) * 100) : 0,
  }))
  rows.push({
    label: '已关闭',
    count: stats.value.closed,
    pct: t ? Math.round((stats.value.closed / t) * 100) : 0,
  })
  return rows
})

const openTotal = computed(() => stats.value.open || 0)
function openPct(count) {
  return openTotal.value ? Math.round((count / openTotal.value) * 100) : 0
}

const trend = computed(() => stats.value.trend || [])
const lastCumulative = computed(() =>
  trend.value.length ? trend.value[trend.value.length - 1].cumulative_closed : 0
)
const sumCreated = computed(() => trend.value.reduce((a, p) => a + p.created, 0))
const sumClosed = computed(() => trend.value.reduce((a, p) => a + p.closed, 0))

const maxCumulative = computed(() => Math.max(1, ...trend.value.map((p) => p.cumulative_closed)))
const maxClosed = computed(() => Math.max(1, ...trend.value.map((p) => p.closed)))

const points = computed(() => {
  const n = trend.value.length || 1
  const step = n > 1 ? plotW / (n - 1) : 0
  return trend.value.map((p, i) => ({
    x: PAD_L + step * i,
    y: PAD_T + plotH - (p.cumulative_closed / maxCumulative.value) * plotH,
    barH: Math.round((p.closed / maxClosed.value) * (plotH * 0.55)),
  }))
})
const linePoints = computed(() => points.value.map((p) => `${p.x},${p.y}`).join(' '))
const gridLines = computed(() => [0, 1, 2, 3].map((i) => ({ y: PAD_T + (plotH / 3) * i })))

async function load() {
  loading.value = true
  error.value = null
  try {
    const params = { days: days.value }
    if (props.projectId) params.project_id = props.projectId
    stats.value = await api.taskStats(params)
  } catch (e) {
    error.value = e
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.projectId, load)
</script>

<style scoped>
.bl-stats-view {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  max-width: 72rem;
}
.bl-stats-bar {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.bl-stats-days {
  width: 8rem;
}
.bl-stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.75rem;
}
.bl-stat-grid .bl-stat {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  background: var(--bl-surface);
  border: 1px solid var(--bl-line);
}
.bl-stat--risk {
  border-color: var(--bl-st-risk);
}
.bl-stat--danger {
  border-color: var(--bl-st-off);
}
.bl-due-note {
  margin: 0;
}
.bl-stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr));
  gap: 0.75rem;
}
.bl-stats-title {
  margin: 0 0 0.625rem;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--bl-ink);
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}
.bl-bar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.bl-bar-row {
  display: grid;
  grid-template-columns: 5.5rem 1fr 2.5rem;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.8125rem;
}
.bl-bar-track {
  height: 0.5rem;
  border-radius: 999px;
  background: var(--bl-col-bg);
  overflow: hidden;
}
.bl-bar-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--bl-accent);
  transition: width 0.16s ease;
}
.bl-bar-count {
  text-align: right;
  color: var(--bl-ink);
  font-weight: 500;
}
.bl-trend {
  width: 100%;
  height: 9.5rem;
  display: block;
}
.bl-trend-grid {
  stroke: var(--bl-line);
  stroke-width: 1;
}
.bl-trend-bar {
  fill: var(--bl-accent-soft);
  stroke: var(--bl-accent);
  stroke-width: 1;
}
.bl-trend-line {
  fill: none;
  stroke: var(--bl-info);
  stroke-width: 2;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.bl-trend-dot {
  fill: var(--bl-surface);
  stroke: var(--bl-info);
  stroke-width: 1.5;
}
.bl-trend-legend {
  display: flex;
  gap: 1rem;
  flex-wrap: wrap;
  font-size: 0.8125rem;
  color: var(--bl-ink-soft);
  margin-top: 0.375rem;
}
.bl-num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.bl-num--danger {
  color: var(--bl-danger);
  font-weight: 600;
}
</style>
