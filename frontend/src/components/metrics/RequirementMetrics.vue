<template>
  <div>
    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!-- 需求统计：处理时长 / 测试打回 / 打回问题 -->
    <section class="stat-grid" aria-label="需求概览">
      <div class="stat-card">
        <span class="stat-label">需求总数</span>
        <span class="stat-value tabular-nums">{{ stats.total }}</span>
        <span class="stat-sub">进行中 {{ stats.doing }} 条 · 已完成 {{ stats.done }} 条</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">平均处理时长</span>
        <span class="stat-value tabular-nums">{{ daysText(stats.avg_handle_days) }}</span>
        <span class="stat-sub">已完成的需求：完成 − 创建</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">测试打回</span>
        <span class="stat-value tabular-nums">{{ stats.reject_count }}</span>
        <span class="stat-sub">打回率 {{ rateText }}</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">打回问题</span>
        <span class="stat-value tabular-nums">{{ stats.rejected_issue_count }}</span>
        <span class="stat-sub">平均每条需求 {{ avgIssuesText }} 个</span>
      </div>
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
.req-table th {
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-soft);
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
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
