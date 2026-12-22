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
      <n-button size="small" :loading="loading" :disabled="loading" @click="load">刷新</n-button>
    </div>

    <div v-if="error" class="bl-error" role="alert">
      <span class="bl-error-text">加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <p v-else-if="loading && !loaded" class="bl-state" role="status">正在加载统计…</p>

    <div v-else :aria-busy="loading ? 'true' : undefined">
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
        还有 <strong class="tabular-nums">{{ stats.no_due }}</strong> 条未完成工单没定截止日期 ——
        它们不进「到期」也不进「逾期」，上面那两格只说明「定了日期的那些」。
      </p>

      <div class="bl-stats-grid">
        <section class="bl-card">
          <h4 class="bl-stats-title">任务完成情况</h4>
          <ul class="bl-bar-list">
            <li v-for="row in statusRows" :key="row.label" class="bl-bar-row">
              <span class="bl-bar-label">
                <i class="bl-status-dot" :class="dotClass(row.label)" aria-hidden="true"></i>
                {{ row.label }}
              </span>
              <span class="bl-bar-track" aria-hidden="true">
                <span class="bl-bar-fill" :class="{ 'bl-bar-fill--done': row.label === '已关闭' }" :style="{ width: `${row.pct}%` }"></span>
              </span>
              <span class="bl-bar-count tabular-nums">{{ row.count }}</span>
            </li>
          </ul>
        </section>

        <section class="bl-card">
          <h4 class="bl-stats-title">各列表未完成统计</h4>
          <ul class="bl-bar-list">
            <li v-for="s in stats.by_status" :key="s.status" class="bl-bar-row">
              <span class="bl-bar-label">
                <i class="bl-status-dot" :class="dotClass(s.status)" aria-hidden="true"></i>
                {{ s.status }}
              </span>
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
        <div class="bl-stats-card-head">
          <h4 class="bl-stats-title">近 {{ days }} 日累积完成趋势</h4>
          <span class="bl-hint">折线 = 累积已完成，柱 = 当天完成（同一根刻度尺）</span>
        </div>
        <div v-if="!trend.length" class="bl-hint">还没有数据。</div>
        <TrendChart v-else :trend="trend" :days="days" svg-class="bl-trend" />
      </section>

      <section class="bl-card bl-member-card">
        <h4 class="bl-stats-title">各成员任务统计</h4>
        <p v-if="!stats.by_assignee.length" class="bl-hint">还没有工单。</p>
        <div v-else class="bl-table-scroll">
        <table class="bl-table">
          <caption class="sr-only">各成员手上的工单数量统计</caption>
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
        </div>
      </section>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import api from '../../api/index.js'
import { errorText } from '../../feedback.js'
import TrendChart from '../TrendChart.vue'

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
const loaded = ref(false)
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

function dotClass(status) {
  return {
    待处理: 'bl-status-dot--idle',
    处理中: 'bl-status-dot--active',
    待确认: 'bl-status-dot--pending',
    已关闭: 'bl-status-dot--done',
  }[status] || 'bl-status-dot--idle'
}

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


let seq = 0
async function load() {
  const mine = ++seq
  loading.value = true
  error.value = null
  try {
    const params = { days: days.value }
    if (props.projectId) params.project_id = props.projectId
    const data = await api.taskStats(params)
    if (mine !== seq) return
    stats.value = data
    loaded.value = true
  } catch (e) {
    if (mine !== seq) return
    error.value = e
  } finally {
    if (mine === seq) loading.value = false
  }
}

onMounted(load)
watch(() => props.projectId, load)
</script>

<style scoped>
.bl-stats-view {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-12);
  min-width: 0;
}
.bl-stats-bar {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  flex-wrap: wrap;
}
.bl-stats-days { width: 8rem; }
.bl-stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
  gap: var(--pm-gap-12);
}
.bl-stat-grid .bl-stat {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-4);
  background: var(--bl-surface);
  border: 1px solid var(--bl-line);
  border-radius: var(--pm-radius-card);
  padding: var(--pm-gap-12) var(--pm-gap-14);
}
.bl-stat--risk { border-color: var(--pm-tag-warning-border); }
.bl-stat--danger { border-color: var(--pm-tag-error-border); }
.bl-stat--danger .bl-stat-value { color: var(--bl-danger); }
.bl-due-note {
  margin: 0;
  padding: var(--pm-gap-8) var(--pm-gap-12);
  background: var(--pm-status-pending-bg);
  border-radius: var(--pm-radius);
  color: var(--pm-status-pending-fg);
}
.bl-due-note strong { color: var(--pm-status-pending-fg); }
.bl-stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 18rem), 1fr));
  gap: var(--pm-gap-12);
}
.bl-stats-grid > .bl-card,
.bl-trend-card,
.bl-member-card {
  padding: var(--pm-gap-16);
}
.bl-stats-card-head,
.bl-stats-title {
  margin: 0 0 var(--pm-gap-12);
  font-size: var(--pm-text-body);
  font-weight: 600;
  color: var(--bl-ink);
}
.bl-stats-card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
}
.bl-stats-card-head .bl-stats-title { margin: 0; }
.bl-bar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-10);
}
.bl-bar-row {
  display: grid;
  grid-template-columns: 6rem minmax(0, 1fr) 2rem;
  align-items: center;
  gap: var(--pm-gap-10);
  font-size: var(--pm-text-sm);
}
.bl-bar-label {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-6);
  color: var(--bl-ink-soft);
  white-space: nowrap;
}
.bl-status-dot { width: 6px; height: 6px; border-radius: 50%; flex: none; }
.bl-status-dot--idle { background: var(--pm-state-idle); }
.bl-status-dot--active { background: var(--pm-state-active); }
.bl-status-dot--pending { background: var(--pm-state-pending); }
.bl-status-dot--done { background: var(--pm-state-done); }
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
  transition: width var(--pm-dur) var(--pm-ease);
}
.bl-bar-fill--done { background: var(--pm-status-done-fg); }
.bl-bar-count {
  text-align: right;
  color: var(--bl-ink);
  font-weight: 500;
}
.bl-num { text-align: right; font-variant-numeric: tabular-nums; }
.bl-num--danger { color: var(--bl-danger); font-weight: 600; }
</style>
