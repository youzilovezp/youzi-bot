<template>
  <div>
    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!--
      需求统计：处理时长 / 测试打回 / 打回问题。
      Bento：需求总数是主卡（跨两列，带「已完成占比」进度条），
      其余三张是次卡 —— 主次在视觉尺寸上分开，不再四张平铺。
    -->
    <section class="bento" aria-label="需求概览">
      <BentoCard
        label="需求总数"
        :value="stats.total"
        :sub="`进行中 ${stats.doing} 条 · 已完成 ${stats.done} 条`"
        hero
        tone="accent"
        :progress="doneRatio"
      />
      <BentoCard
        label="平均处理时长"
        :value="daysText(stats.avg_handle_days)"
        sub="已完成的需求：完成 − 创建"
      />
      <BentoCard
        label="测试打回"
        :value="stats.reject_count"
        :sub="`打回率 ${rateText}`"
        :tone="stats.reject_count > 0 ? 'warn' : 'plain'"
      />
      <BentoCard
        label="打回问题"
        :value="stats.rejected_issue_count"
        :sub="`平均每条需求 ${avgIssuesText} 个`"
      />
    </section>

    <p class="note req-note">
      处理时长 = 需求标为「已完成」的时间 − 创建时间；打回 = 验收判「不通过」的次数；
      打回率 = 打回次数 ÷ 提交复验次数（{{ stats.submit_count }} 次）；
      打回问题 = 被打回的工单数（同一张只算一次）。
    </p>

    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">各需求统计</h3>
        <n-button size="small" :loading="loading" @click="load">刷新</n-button>
      </div>
      <div v-if="!rows.length" class="empty-line">还没有需求。</div>
      <table v-else class="req-table">
        <thead>
          <tr>
            <th scope="col">需求</th>
            <th scope="col">项目</th>
            <th scope="col">状态</th>
            <th scope="col" class="num">处理时长（天）</th>
            <th scope="col" class="num">打回次数</th>
            <th scope="col" class="num">打回问题数</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.id">
            <td>{{ r.title }}</td>
            <td>{{ r.project_name || '—' }}</td>
            <td>
              <span
                class="pm-status-pill"
                :class="r.status === '已完成' ? 'pm-status-pill--已关闭' : 'pm-status-pill--处理中'"
              >
                {{ r.status }}
              </span>
            </td>
            <td class="num tabular-nums">{{ r.handle_days == null ? '—' : r.handle_days }}</td>
            <td class="num tabular-nums">{{ r.reject_count }}</td>
            <td class="num tabular-nums">{{ r.rejected_issue_count }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../../api/index.js'
import BentoCard from './BentoCard.vue'
import { errorText } from '../../feedback.js'

const loading = ref(false)
const error = ref(null)

const stats = ref({
  total: 0,
  doing: 0,
  done: 0,
  avg_handle_days: null,
  handle_samples: 0,
  reject_count: 0,
  submit_count: 0,
  reject_rate: null,
  rejected_issue_count: 0,
  avg_rejected_issues: null,
  by_requirement: [],
})

const rows = computed(() => stats.value.by_requirement || [])

function daysText(v) {
  return v == null ? '—' : `${Number(v).toFixed(1)} 天`
}

const rateText = computed(() => {
  const r = stats.value.reject_rate
  if (r == null) return '—'
  return `${Math.round(r * 100)}%`
})

const avgIssuesText = computed(() => {
  const v = stats.value.avg_rejected_issues
  return v == null ? '—' : Number(v).toFixed(2)
})

/** 主卡进度条：已完成占比。分母是需求总数（口径与上面的数字同源）。 */
const doneRatio = computed(() => {
  const t = stats.value.total || 0
  return t ? stats.value.done / t : null
})

async function load() {
  loading.value = true
  error.value = null
  try {
    stats.value = await api.requirementStats()
  } catch (e) {
    error.value = e
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
/* Bento 网格：列数由可用宽度决定（auto-fit），主卡跨 2 列。
 *
 * 为什么不是写死 4 列：4 张卡里 1 张主卡（占 2 格）一共是 5 格，
 * 写死 4 列会排成「3 + 1」—— 第二行只剩一张卡、右边空三格。
 * auto-fit 在 1440 宽下正好给 5 列（内容宽 ~1136px / 最小 200px），
 * 5 格一行排满；窗口变窄时自然折成 2 行，dense 保证不留空洞。
 */
.bento {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  grid-auto-flow: dense;
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-16);
}
.req-note {
  margin: 0 0 var(--pm-gap-16);
  line-height: 1.6;
}
.req-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--pm-text-body);
}
.req-table th,
.req-table td {
  padding: 8px 10px;
  text-align: left;
  border-bottom: 1px solid var(--pm-line);
}
/* 表头吸顶：表格在面板里滚，滚到表头时它不该滚走 */
.req-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--pm-surface-sunken);
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-soft);
}
.req-table tbody tr:hover td {
  background: var(--pm-surface-hover);
}
.req-table .num {
  text-align: right;
}
.empty-line {
  padding: var(--pm-gap-12) 0;
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
}
@media (max-width: 980px) {
  .bento {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 560px) {
  .bento {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
