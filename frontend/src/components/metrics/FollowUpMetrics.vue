<template>
  <div>
    <div class="yz-toolbar fu-toolbar">
      <!-- 区间下拉的宽度挂在包裹层：YzSelect 的根是 Reka 的 Root（不渲染 DOM），
           class 落不到可见的触发器上。 -->
      <div class="metrics-days">
        <YzSelect
          v-model="days"
          :options="dayOptions"
          aria-label="趋势区间"
          @update:model-value="load"
        />
      </div>
      <YzButton :loading="loading" @click="load">刷新</YzButton>
    </div>

    <div v-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <YzButton @click="load">重试</YzButton>
    </div>

    <!-- 首次加载期间遮罩盖住整块：stats 初值是 0，不遮的话「正在加载」会被读成
         「一条需求都没有」—— 那是错的结论。切换区间时同一份旧数据留在下面，
         遮罩只盖住不让人点，不会闪成一张空表。 -->
    <YzSpinner :show="loading" label="正在加载快速跟进统计">
      <!--
        四张数：总数 / 已完成 / 未来 1 天内到期 / 已逾期。
        Bento：需求总数是主卡（跨两列，带完成率进度条），其余三张是次卡。
      -->
      <section class="bento" aria-label="需求交付概览">
        <BentoCard
          label="需求总数"
          :value="stats.total"
          :sub="`未完成 ${stats.open} 条`"
          hero
          tone="accent"
          :progress="stats.completion_rate"
        />
        <BentoCard
          label="已完成"
          :value="stats.closed"
          :sub="`完成率 ${stats.completion_rate == null ? '—' : percent(stats.completion_rate)}`"
          tone="done"
        />
        <BentoCard
          label="未来 1 天内到期"
          :value="stats.due_soon"
          sub="未完成且有截止日期"
          :tone="stats.due_soon > 0 ? 'warn' : 'plain'"
        />
        <BentoCard
          label="已逾期"
          :value="stats.overdue"
          sub="未完成且过了截止日期"
          :tone="stats.overdue > 0 ? 'danger' : 'plain'"
        />
      </section>

      <p v-if="stats.no_due > 0" class="yz-note due-note">
        另有 <b class="tabular-nums">{{ stats.no_due }}</b> 条未完成需求没定截止日期，
        不计入「到期」和「逾期」，可在卡片详情补充。
      </p>

      <!-- 响应与完成时效：未接受 / 平均接受耗时 / 平均完成耗时 / 未接受挂起 -->
      <section class="bento" aria-label="响应与完成时效">
        <BentoCard
          label="未接受"
          :value="stats.unaccepted"
          sub="研发还没点「开始处理」"
          :tone="stats.unaccepted > 0 ? 'warn' : 'plain'"
        />
        <BentoCard
          label="平均接受耗时"
          :value="hours(stats.avg_accept_hours)"
          sub="创建 → 开始处理（小时）"
        />
        <BentoCard
          label="平均完成耗时"
          :value="hours(stats.avg_complete_hours)"
          sub="开始处理 → 关闭（小时）"
        />
        <BentoCard
          label="平均未接受挂起"
          :value="hours(stats.avg_unaccepted_pending_hours)"
          sub="未接受的任务已挂多久（小时）"
        />
      </section>

      <p class="yz-note timing-note">
        接受 = 研发把卡片从「待处理」推到「处理中」；接受耗时 = 开始处理 − 创建；
        完成耗时 = 关闭 − 开始处理；未接受 = 还没点开始处理。
        统计对象是需求（卡片就是需求在看板上的那张脸）。
      </p>

      <!-- 例外说明：验收打回生成的卡片没有需求，它不进这套按需求的统计 -->
      <p class="yz-note exception-note">
        例外：验收打回自动生成的卡片不属于任何需求（打回针对的是一轮验收），
        它们在看板上继续流转，但不计入本页任何数字。
      </p>

      <div class="panel-grid">
        <section class="yz-card">
          <div class="yz-card__head">
            <h3 class="yz-card__title">需求状态分布</h3>
            <span class="yz-note yz-note--inline">按接受 / 完成分</span>
          </div>
          <div class="yz-card__body">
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
          </div>
        </section>

        <section class="yz-card">
          <div class="yz-card__head">
            <h3 class="yz-card__title">各列表未完成统计</h3>
            <span class="yz-note yz-note--inline">只看没关掉的</span>
          </div>
          <div class="yz-card__body">
            <ul class="bar-list">
              <li v-for="s in stats.by_status" :key="s.status" class="bar-row">
                <span class="bar-label">
                  <span class="yz-dot" :class="`yz-dot--${s.status}`" aria-hidden="true" />
                  {{ s.status }}
                </span>
                <span class="bar-track" aria-hidden="true">
                  <span class="bar-fill" :style="{ width: `${openPct(s.count)}%` }" />
                </span>
                <span class="bar-count tabular-nums">{{ s.count }}</span>
              </li>
            </ul>
          </div>
        </section>
      </div>

      <!-- 各月需求量 / 平均接受耗时 / 平均完成耗时 -->
      <section class="yz-card fu-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">各月需求量</h3>
          <span class="yz-note yz-note--inline">按创建月份；耗时单位小时</span>
        </div>
        <div class="yz-card__body">
          <!-- 空状态只在拿到过数据之后才出：接口还没回来时数组是空的，
               那时候说「还没有数据」是把「正在加载」说成了「一条都没有」。 -->
          <YzEmpty
            v-if="loaded && !stats.monthly.length"
            title="还没有数据"
            description="需求建出来之后，这里按月列出需求量与两个耗时。"
          />
          <table v-else-if="stats.monthly.length" class="member-table">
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
        </div>
      </section>

      <!-- 近 N 日累积完成趋势 -->
      <section class="yz-card fu-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">近 {{ days }} 日累积完成趋势</h3>
          <span class="yz-note yz-note--inline">折线=累积已完成，柱=当天完成</span>
        </div>
        <div class="yz-card__body">
          <YzEmpty
            v-if="loaded && !trend.length"
            title="还没有数据"
            description="这区间里没有完成记录，曲线画不出来。"
          />
          <TrendChart v-else-if="trend.length" :trend="trend" :days="days" svg-class="chart" />
        </div>
      </section>

      <!-- 各成员需求统计 -->
      <section class="yz-card fu-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">各成员需求统计</h3>
        </div>
        <div class="yz-card__body">
          <YzEmpty
            v-if="loaded && !stats.by_assignee.length"
            title="还没有需求"
            description="需求指派出去之后，这里按人列出条数与耗时。"
          />
          <table v-else-if="stats.by_assignee.length" class="member-table">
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
        </div>
      </section>

      <!-- 未接受需求挂起时长（按需求） -->
      <section class="yz-card fu-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">未接受需求挂起时长（按需求）</h3>
          <span class="yz-note yz-note--inline">挂得最久的前 10 条</span>
        </div>
        <div class="yz-card__body">
          <YzEmpty
            v-if="loaded && !stats.unaccepted_tasks.length"
            title="没有被挂起的未接受需求"
            description="所有需求都已经开始处理了。"
          />
          <table v-else-if="stats.unaccepted_tasks.length" class="member-table">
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
                <td class="cell-main">{{ t.title }}</td>
                <td>{{ t.assignee_name || '未指派' }}</td>
                <td class="num tabular-nums overdue-cell">{{ t.pending_hours }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </YzSpinner>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../../api/index.js'
import { errorText } from '../../feedback.js'
import BentoCard from './BentoCard.vue'
import TrendChart from '../TrendChart.vue'
import YzButton from '../ui/YzButton.vue'
import YzEmpty from '../ui/YzEmpty.vue'
import YzSelect from '../ui/YzSelect.vue'
import YzSpinner from '../ui/YzSpinner.vue'

const days = ref(7)
const dayOptions = [
  { label: '近 7 日', value: 7 },
  { label: '近 14 日', value: 14 },
  { label: '近 30 日', value: 30 },
]

const loading = ref(false)
const error = ref(null)
/** 拿到过一次数据：空状态要等它为真，否则加载中的空数组会被读成「没有数据」 */
const loaded = ref(false)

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
    loaded.value = true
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
  justify-content: flex-end;
  margin-bottom: 0.75rem;
}
.metrics-days {
  width: 9rem;
}
/* 宽度落在触发器上：YzSelect 的根只是 inline-flex 容器（不渲染 DOM 的 Reka Root），
   包裹层给宽度时触发器默认只按 min-width 撑。 */
.metrics-days :deep(.yz-select__trigger) {
  width: 100%;
}
/* Bento 网格：列数由可用宽度决定（auto-fit），主卡跨 2 列。
 *
 * 为什么不是写死 4 列：4 张卡里 1 张主卡（占 2 格）一共是 5 格，
 * 写死 4 列会排成「3 + 1」—— 第二行只剩一张卡、右边空三格。
 * auto-fit 在宽屏下正好给 5 列，一行排满；窗口变窄时自然折成 2 行，
 * dense 保证不留空洞。
 */
.bento {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12.5rem, 1fr));
  grid-auto-flow: dense;
  gap: 0.75rem;
  margin-bottom: 1rem;
}
.due-note,
.timing-note,
.exception-note {
  margin: 0 0 1rem;
  line-height: 1.6;
}
.exception-note {
  color: var(--yz-ink-faint);
}
.yz-note--inline {
  margin: 0;
}
.panel-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}
.fu-panel {
  margin-bottom: 0.75rem;
}
.bar-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.5rem;
}
.bar-row {
  display: grid;
  grid-template-columns: 8rem minmax(0, 1fr) 2.5rem;
  align-items: center;
  gap: 0.625rem;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.bar-label {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
}
.bar-track {
  height: 0.5rem;
  background: var(--yz-well);
  border-radius: var(--yz-radius-pill);
  overflow: hidden;
}
.bar-fill {
  display: block;
  height: 100%;
  background: var(--yz-accent);
  border-radius: var(--yz-radius-pill);
  transition: width var(--yz-dur) var(--yz-ease);
}
.bar-fill--done {
  background: var(--yz-pill-done-fg);
}
.bar-count {
  text-align: right;
  color: var(--yz-ink);
  font-weight: 500;
}
.member-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--yz-text-body);
}
.member-table th,
.member-table td {
  padding: 0.5rem 0.625rem;
  text-align: left;
  border-bottom: 1px solid var(--yz-line);
}
.member-table tbody tr:last-child td {
  border-bottom: 0;
}
.member-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--yz-sunken);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  color: var(--yz-ink-soft);
  white-space: nowrap;
}
.member-table tbody tr:hover td {
  background: var(--yz-hover);
}
.member-table .num {
  text-align: right;
}
.cell-main {
  font-weight: 500;
}
/* 数据行里的链接默认是墨色：一片蓝会把注意力从数字上引走，hover 才转强调色 */
.member-link {
  color: var(--yz-ink);
  text-decoration: none;
}
.member-link:hover {
  color: var(--yz-accent);
  text-decoration: underline;
}
.member-link:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: 0.1875rem;
}
.overdue-cell {
  color: var(--yz-danger);
  font-weight: 600;
}
@media (max-width: 980px) {
  .bento {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .panel-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 560px) {
  .bento {
    grid-template-columns: minmax(0, 1fr);
  }
  .bar-row {
    grid-template-columns: 6rem minmax(0, 1fr) 2rem;
  }
  .metrics-days {
    width: auto;
    flex: 1;
  }
}
</style>
