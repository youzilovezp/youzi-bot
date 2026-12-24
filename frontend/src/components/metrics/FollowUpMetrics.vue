<template>
  <div>
    <div class="fu-toolbar">
      <n-select
        v-model:value="days"
        :options="dayOptions"
        aria-label="趋势区间"
        class="metrics-days"
        @update:value="load"
      />
      <n-button :loading="loading" @click="load">刷新</n-button>
    </div>

    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!-- 四张数：总数 / 已完成 / 未来 1 天内到期 / 已逾期 -->
    <section class="stat-grid" aria-label="需求交付概览">
      <div class="stat-card">
        <span class="stat-label">需求总数</span>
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
      另有 <b class="tabular-nums">{{ stats.no_due }}</b> 条未完成需求没定截止日期，
      不计入「到期」和「逾期」，可在卡片详情补充。
    </p>

    <!-- 响应与完成时效：未接受 / 平均接受耗时 / 平均完成耗时 / 未接受挂起 -->
    <section class="stat-grid stat-grid--timing" aria-label="响应与完成时效">
      <div class="stat-card">
        <span class="stat-label">未接受</span>
        <span class="stat-value tabular-nums">{{ stats.unaccepted }}</span>
        <span class="stat-sub">研发还没点「开始处理」</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">平均接受耗时</span>
        <span class="stat-value tabular-nums">{{ hours(stats.avg_accept_hours) }}</span>
        <span class="stat-sub">创建 → 开始处理（小时）</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">平均完成耗时</span>
        <span class="stat-value tabular-nums">{{ hours(stats.avg_complete_hours) }}</span>
        <span class="stat-sub">开始处理 → 关闭（小时）</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">平均未接受挂起</span>
        <span class="stat-value tabular-nums">
          {{ hours(stats.avg_unaccepted_pending_hours) }}
        </span>
        <span class="stat-sub">未接受的任务已挂多久（小时）</span>
      </div>
    </section>

    <p class="note timing-note">
      接受 = 研发把卡片从「待处理」推到「处理中」；接受耗时 = 开始处理 − 创建；
      完成耗时 = 关闭 − 开始处理；未接受 = 还没点开始处理。
      统计对象是需求（卡片就是需求在看板上的那张脸）。
    </p>

    <!-- 例外说明：验收打回生成的卡片没有需求，它不进这套按需求的统计 -->
    <p class="note exception-note">
      例外：验收打回自动生成的卡片不属于任何需求（打回针对的是一轮验收），
      它们在看板上继续流转，但不计入本页任何数字。
    </p>

    <div class="panel-grid">
      <section class="pm-card">
        <div class="pm-card-head">
          <h3 class="pm-card-title">需求状态分布</h3>
          <span class="note">按接受 / 完成分</span>
        </div>
        <ul class="bar-list">
          <li v-for="s in stats.accept_states" :key="s.state" class="bar-row">
            <span class="bar-label">{{ s.state }}</span>
            <span class="bar-track" aria-hidden="true">
              <span
                class="bar-fill"
                :class="{ 'bar-fill--done': s.state === '已完成' }"
                :style="{ width: `${pct(s.count)}%` }"
              />
            </span>
            <span class="bar-count tabular-nums">{{ s.count }}</span>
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

    <!-- 各月需求量 / 平均接受耗时 / 平均完成耗时 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">各月需求量</h3>
        <span class="note">按创建月份；耗时单位小时</span>
      </div>
      <div v-if="!stats.monthly.length" class="empty-line">还没有数据。</div>
      <table v-else class="member-table month-table">
        <thead>
          <tr>
            <th scope="col">月份</th>
            <th scope="col" class="num">需求量</th>
            <th scope="col" class="num">平均接受耗时</th>
            <th scope="col" class="num">平均完成耗时</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in stats.monthly" :key="m.month">
            <td class="tabular-nums">{{ m.month }}</td>
            <td class="num tabular-nums">{{ m.count }}</td>
            <td class="num tabular-nums">{{ hours(m.avg_accept_hours) }}</td>
            <td class="num tabular-nums">{{ hours(m.avg_complete_hours) }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 近 N 日累积完成趋势 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">近 {{ days }} 日累积完成趋势</h3>
        <span class="note">折线=累积已完成，柱=当天完成</span>
      </div>
      <div v-if="!trend.length" class="empty-line">还没有数据。</div>
      <TrendChart v-else :trend="trend" :days="days" svg-class="chart" />
    </section>

    <!-- 各成员需求统计 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">各成员需求统计</h3>
      </div>
      <div v-if="!stats.by_assignee.length" class="empty-line">还没有需求。</div>
      <table v-else class="member-table">
        <thead>
          <tr>
            <th scope="col">成员</th>
            <th scope="col" class="num">需求总数</th>
            <th scope="col" class="num">已完成</th>
            <th scope="col" class="num">未完成</th>
            <th scope="col" class="num">已逾期</th>
            <th scope="col" class="num">平均完成耗时</th>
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
            <td class="num tabular-nums">{{ hours(m.avg_complete_hours) }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 未接受需求挂起时长（按需求） -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">未接受需求挂起时长（按需求）</h3>
        <span class="note">挂得最久的前 10 条</span>
      </div>
      <div v-if="!stats.unaccepted_tasks.length" class="empty-line">
        没有被挂起的未接受需求。
      </div>
      <table v-else class="member-table">
        <thead>
          <tr>
            <th scope="col">编号</th>
            <th scope="col">任务</th>
            <th scope="col">负责人</th>
            <th scope="col" class="num">挂起时长（小时）</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in stats.unaccepted_tasks" :key="t.id">
            <td class="tabular-nums">{{ t.code }}</td>
            <td>{{ t.title }}</td>
            <td>{{ t.assignee_name || '未指派' }}</td>
            <td class="num tabular-nums overdue-cell">{{ t.pending_hours }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../../api/index.js'
import { errorText } from '../../feedback.js'
import TrendChart from '../TrendChart.vue'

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
  accept_states: [],
  unaccepted: 0,
  avg_accept_hours: null,
  avg_complete_hours: null,
  avg_unaccepted_pending_hours: null,
  monthly: [],
  unaccepted_tasks: [],
})

function percent(v) {
  return `${Math.round(v * 100)}%`
}

function hours(v) {
  return v == null ? '—' : Number(v).toFixed(1)
}

const pct = (count) => {
  const t = stats.value.total || 0
  return t ? Math.round((count / t) * 100) : 0
}

/** 未完成各列表：分母用未完成总数，三条合起来才是 100% */
const openTotal = computed(() => stats.value.open || 0)
function openPct(count) {
  if (!openTotal.value) return 0
  return Math.round((count / openTotal.value) * 100)
}

const trend = computed(() => stats.value.trend || [])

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
.fu-toolbar {
  display: flex;
  justify-content: flex-end;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-12);
}
.metrics-days { width: 9rem; }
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
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  box-shadow: var(--pm-shadow-panel);
}
.stat-card--warn {
  border-color: var(--pm-tag-warning-border);
}
.stat-card--danger {
  border-color: var(--pm-danger-strong);
}
.stat-label {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.stat-value {
  font-size: 1.5rem;
  line-height: 1.15;
  font-weight: 600;
  color: var(--pm-ink);
}
.stat-sub {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
}
.due-note,
.timing-note,
.exception-note {
  margin: 0 0 var(--pm-gap-16);
}
.exception-note {
  color: var(--pm-ink-ghost);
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
  grid-template-columns: 8rem minmax(0, 1fr) 2.5rem;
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
  height: 0.5rem;
  background: var(--pm-layer);
  border-radius: 4px;
  overflow: hidden;
}
.bar-fill {
  display: block;
  height: 100%;
  background: var(--pm-accent);
  border-radius: 999px;
  transition: width var(--pm-dur) var(--pm-ease);
}
.bar-fill--done {
  background: var(--pm-status-done-fg);
}
.bar-count {
  text-align: right;
  color: var(--pm-ink);
  font-weight: 500;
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
@media (max-width: 560px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .bar-row {
    grid-template-columns: 6rem minmax(0, 1fr) 2rem;
  }
}
</style>
