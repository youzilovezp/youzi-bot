<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">度量</h2>
        <p class="pm-page-sub">
          工单（缺陷）统计：手上有多少活、哪些要到期、哪些已经逾期、谁压了多少。
          数的是团队正在干的活，不是项目排名；这份统计所有成员都能看。
        </p>
      </div>
      <div class="pm-toolbar">
        <n-select
          v-model:value="days"
          :options="dayOptions"
          aria-label="趋势区间"
          style="width: 130px"
          @update:value="load"
        />
        <n-button :loading="loading" @click="load">刷新</n-button>
      </div>
    </header>

    <div v-if="error" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!-- 四张数：总数 / 已完成 / 未来 1 天内到期 / 已逾期 -->
    <section class="stat-grid" aria-label="任务概览">
      <div class="stat-card">
        <span class="stat-label">任务总数</span>
        <span class="stat-value tabular-nums">{{ stats.total }}</span>
        <span class="stat-sub">未完成 {{ stats.open }} 条</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">已完成</span>
        <span class="stat-value tabular-nums">{{ stats.closed }}</span>
        <span class="stat-sub">
          完成率 {{ stats.completion_rate == null ? '—' : percent(stats.completion_rate) }}
        </span>
      </div>
      <div class="stat-card" :class="{ 'stat-card--warn': stats.due_soon > 0 }">
        <span class="stat-label">未来 1 天内到期</span>
        <span class="stat-value tabular-nums">{{ stats.due_soon }}</span>
        <span class="stat-sub">未完成且有截止日期</span>
      </div>
      <div class="stat-card" :class="{ 'stat-card--danger': stats.overdue > 0 }">
        <span class="stat-label">已逾期</span>
        <span class="stat-value tabular-nums">{{ stats.overdue }}</span>
        <span class="stat-sub">未完成且过了截止日期</span>
      </div>
    </section>

    <p v-if="stats.no_due > 0" class="note due-note">
      还有 <b class="tabular-nums">{{ stats.no_due }}</b> 条未完成工单没定截止日期 ——
      它们不进「到期」也不进「逾期」，所以上面那两格数只说明「定了日期的那些」，
      不代表一切正常。到工单详情里可以补上截止日期。
    </p>

    <!-- 任务完成情况 + 各列表未完成统计 -->
    <div class="panel-grid">
      <section class="pm-card">
        <div class="pm-card-head">
          <h3 class="pm-card-title">任务完成情况</h3>
        </div>
        <ul class="bar-list">
          <li v-for="row in statusRows" :key="row.label" class="bar-row">
            <span class="bar-label">{{ row.label }}</span>
            <span class="bar-track" aria-hidden="true">
              <span
                class="bar-fill"
                :class="row.cls"
                :style="{ width: `${row.pct}%` }"
              />
            </span>
            <span class="bar-count tabular-nums">{{ row.count }}</span>
          </li>
        </ul>
      </section>

      <section class="pm-card">
        <div class="pm-card-head">
          <h3 class="pm-card-title">各列表未完成统计</h3>
          <span class="note">只看没关掉的</span>
        </div>
        <ul class="bar-list">
          <li v-for="s in stats.by_status" :key="s.status" class="bar-row">
            <span class="bar-label">
              <span class="pm-dot" :class="`pm-dot--${s.status}`" aria-hidden="true" />
              {{ s.status }}
            </span>
            <span class="bar-track" aria-hidden="true">
              <span class="bar-fill" :style="{ width: `${openPct(s.count)}%` }" />
            </span>
            <span class="bar-count tabular-nums">{{ s.count }}</span>
          </li>
        </ul>
      </section>
    </div>

    <!-- 近 N 日累积完成趋势 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">近 {{ days }} 日累积完成趋势</h3>
        <span class="note">折线=累积已完成，柱=当天完成</span>
      </div>
      <div v-if="!trend.length" class="empty-line">还没有数据。</div>
      <div v-else class="chart-wrap">
        <svg
          class="chart"
          :viewBox="`0 0 ${CHART_W} ${CHART_H}`"
          role="img"
          :aria-label="`近 ${days} 日累积完成趋势图`"
        >
          <!-- 网格线 -->
          <line
            v-for="(g, i) in gridLines"
            :key="`g${i}`"
            :x1="PAD_L"
            :x2="CHART_W - PAD_R"
            :y1="g.y"
            :y2="g.y"
            class="chart-grid"
          />
          <!-- 当天完成柱 -->
          <rect
            v-for="(p, i) in points"
            :key="`b${i}`"
            :x="p.x - barW / 2"
            :y="CHART_H - PAD_B - p.barH"
            :width="barW"
            :height="p.barH"
            class="chart-bar"
          />
          <!-- 累积完成折线 -->
          <polyline :points="linePoints" class="chart-line" />
          <circle
            v-for="(p, i) in points"
            :key="`c${i}`"
            :cx="p.x"
            :cy="p.y"
            r="2.6"
            class="chart-dot"
          />
        </svg>
        <div class="chart-axis">
          <span v-for="(p, i) in points" :key="`a${i}`" class="chart-tick tabular-nums">
            {{ p.short }}
          </span>
        </div>
        <div class="chart-legend">
          <span>累积已完成：<b class="tabular-nums">{{ lastCumulative }}</b></span>
          <span>
            区间内新增：<b class="tabular-nums">{{ sumCreated }}</b>
          </span>
          <span>
            区间内完成：<b class="tabular-nums">{{ sumClosed }}</b>
          </span>
        </div>
      </div>
    </section>

    <!-- 各成员任务统计 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">各成员任务统计</h3>
      </div>
      <div v-if="!stats.by_assignee.length" class="empty-line">还没有工单。</div>
      <table v-else class="member-table">
        <thead>
          <tr>
            <th scope="col">成员</th>
            <th scope="col" class="num">任务总数</th>
            <th scope="col" class="num">已完成</th>
            <th scope="col" class="num">未完成</th>
            <th scope="col" class="num">已逾期</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in stats.by_assignee" :key="m.user_id || 'none'">
            <td>
              <!-- 个人事实清单的入口放在这里：这条统计本来就在讲某个人手上的活，
                   从名字点进去看他的事实清单，不用再造一个「个人层」tab -->
              <router-link
                v-if="m.user_id"
                class="member-link"
                :to="`/personal/${m.user_id}`"
                :aria-label="`看 ${m.name} 的事实清单`"
              >
                {{ m.name }}
              </router-link>
              <span v-else>{{ m.name }}</span>
            </td>
            <td class="num tabular-nums">{{ m.total }}</td>
            <td class="num tabular-nums">{{ m.closed }}</td>
            <td class="num tabular-nums">{{ m.open }}</td>
            <td class="num tabular-nums" :class="{ 'overdue-cell': m.overdue > 0 }">
              {{ m.overdue }}
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api/index.js'
import { errorText } from '../feedback.js'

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
const CHART_H = 170
const PAD_L = 8
const PAD_R = 8
const PAD_B = 16
const PAD_T = 10
const barW = 14

function percent(v) {
  return `${Math.round(v * 100)}%`
}

const doneRow = computed(() => {
  const t = stats.value.total
  return {
    label: '已关闭',
    count: stats.value.closed,
    pct: t ? Math.round((stats.value.closed / t) * 100) : 0,
    cls: 'bar-fill--done',
  }
})

const statusRows = computed(() => {
  const t = stats.value.total
  const rows = (stats.value.by_status || []).map((s) => ({
    label: s.status,
    count: s.count,
    pct: t ? Math.round((s.count / t) * 100) : 0,
    cls: `bar-fill--${s.status}`,
  }))
  rows.push(doneRow.value)
  return rows
})

/** 未完成各列表：分母用未完成总数，四条合起来才是 100% */
const openTotal = computed(() => stats.value.open || 0)
function openPct(count) {
  if (!openTotal.value) return 0
  return Math.round((count / openTotal.value) * 100)
}

const trend = computed(() => stats.value.trend || [])
const lastCumulative = computed(() =>
  trend.value.length ? trend.value[trend.value.length - 1].cumulative_closed : 0
)
const sumCreated = computed(() => trend.value.reduce((a, p) => a + p.created, 0))
const sumClosed = computed(() => trend.value.reduce((a, p) => a + p.closed, 0))

const maxCumulative = computed(() => {
  const m = Math.max(1, ...trend.value.map((p) => p.cumulative_closed))
  return m
})
const maxClosed = computed(() => Math.max(1, ...trend.value.map((p) => p.closed)))

const plotH = CHART_H - PAD_T - PAD_B
const plotW = CHART_W - PAD_L - PAD_R

const points = computed(() => {
  const n = trend.value.length || 1
  const step = n > 1 ? plotW / (n - 1) : 0
  return trend.value.map((p, i) => {
    const x = PAD_L + step * i
    const y = PAD_T + plotH - (p.cumulative_closed / maxCumulative.value) * plotH
    const barH = Math.round((p.closed / maxClosed.value) * (plotH * 0.55))
    return {
      x,
      y,
      barH,
      short: String(p.date || '').slice(5),
      created: p.created,
      closed: p.closed,
      cumulative: p.cumulative_closed,
    }
  })
})

const linePoints = computed(() =>
  points.value.map((p) => `${p.x},${p.y}`).join(' ')
)

const gridLines = computed(() => {
  const out = []
  for (let i = 0; i <= 3; i += 1) {
    out.push({ y: PAD_T + (plotH / 3) * i })
  }
  return out
})

async function load() {
  loading.value = true
  error.value = null
  try {
    stats.value = await api.taskStats({ days: days.value })
  } catch (e) {
    error.value = e
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-12);
}
.stat-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--pm-gap-12) var(--pm-gap-16);
  background: var(--pm-surface);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
}
.stat-card--warn {
  border-color: var(--pm-warning, #b8860b);
}
.stat-card--danger {
  border-color: var(--pm-danger);
}
.stat-label {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.stat-value {
  font-size: 28px;
  line-height: 1.15;
  font-weight: 600;
  color: var(--pm-ink);
}
.stat-sub {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.due-note {
  margin: 0 0 var(--pm-gap-16);
}
.panel-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-12);
}
.bar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--pm-gap-8);
}
.bar-row {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr) 40px;
  align-items: center;
  gap: var(--pm-gap-10);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.bar-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.bar-track {
  height: 8px;
  background: var(--pm-layer);
  border-radius: 4px;
  overflow: hidden;
}
.bar-fill {
  display: block;
  height: 100%;
  background: var(--pm-accent);
  border-radius: 4px;
  transition: width var(--pm-dur) var(--pm-ease);
}
.bar-fill--已关闭 {
  background: var(--pm-success, #2f7d4f);
}
.bar-fill--待确认 {
  background: var(--pm-warning, #b8860b);
}
.bar-count {
  text-align: right;
  color: var(--pm-ink);
  font-weight: 500;
}
.chart-wrap {
  padding-top: var(--pm-gap-8);
}
.chart {
  width: 100%;
  height: 170px;
  display: block;
}
.chart-grid {
  stroke: var(--pm-line);
  stroke-width: 1;
}
.chart-bar {
  fill: var(--pm-accent-subtle, rgba(0, 107, 158, 0.18));
}
.chart-line {
  fill: none;
  stroke: var(--pm-accent);
  stroke-width: 2;
  stroke-linejoin: round;
}
.chart-dot {
  fill: var(--pm-accent);
}
.chart-axis {
  display: flex;
  justify-content: space-between;
  padding: 0 8px;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.chart-legend {
  display: flex;
  gap: var(--pm-gap-16);
  margin-top: var(--pm-gap-8);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.chart-legend b {
  color: var(--pm-ink);
}
.member-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--pm-text-body);
}
.member-table th,
.member-table td {
  padding: 8px 10px;
  text-align: left;
  border-bottom: 1px solid var(--pm-line);
}
.member-table th {
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-soft);
}
.member-table .num {
  text-align: right;
}
.member-link {
  color: var(--pm-accent);
  text-decoration: none;
}
.member-link:hover {
  text-decoration: underline;
}
.overdue-cell {
  color: var(--pm-danger);
  font-weight: 600;
}
.empty-line {
  padding: var(--pm-gap-12) 0;
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
}
@media (max-width: 980px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .panel-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
