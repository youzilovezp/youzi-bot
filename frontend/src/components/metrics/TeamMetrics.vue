<template>
  <div>
    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!-- 窗口选择：口径是「期间」指标，不给窗口就没有分母。
         默认后端按本季度算，这里显式摆出来让人知道正在看哪一段。 -->
    <div class="tm-window">
      <n-date-picker
        v-model:formatted-value="form.start"
        type="date"
        value-format="yyyy-MM-dd"
        placeholder="开始日期"
        class="tm-date"
        aria-label="统计开始日期"
      />
      <span class="tm-dash" aria-hidden="true">至</span>
      <n-date-picker
        v-model:formatted-value="form.end"
        type="date"
        value-format="yyyy-MM-dd"
        placeholder="结束日期"
        class="tm-date"
        aria-label="统计结束日期"
      />
      <n-button type="primary" :loading="loading" @click="applyWindow">按这段时间统计</n-button>
      <n-button :disabled="loading" @click="resetWindow">回到本季度</n-button>
    </div>

    <p class="note tm-note">
      口径版本 <span class="mono-code">{{ data.caliber_version || 'v1' }}</span> ·
      计算于 {{ formatDateTime(data.computed_at) }} ·
      统计区间 {{ windowText }}
    </p>

    <!-- 核心三指标：接手数 / 一次通过率 / 平均验收轮次（T5 的验收标准） -->
    <section class="stat-grid" aria-label="团队核心指标">
      <div class="stat-card">
        <span class="stat-label">接手数</span>
        <span class="stat-value tabular-nums">{{ data.assignment_count?.value ?? '—' }}</span>
        <span class="stat-sub">期内新建立的接手记录</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">一次通过率</span>
        <span class="stat-value tabular-nums">{{ pctText(data.first_pass_rate) }}</span>
        <span class="stat-sub">
          第一轮就过的项目 ÷ 期内提交的项目
          <template v-if="data.first_pass_rate?.denominator">
            （{{ data.first_pass_rate.numerator }}/{{ data.first_pass_rate.denominator }}）
          </template>
        </span>
      </div>
      <div class="stat-card">
        <span class="stat-label">平均验收轮次</span>
        <span class="stat-value tabular-nums">{{ numText(data.avg_acceptance_rounds?.value) }}</span>
        <span class="stat-sub">
          只统计已通过项目
          <template v-if="data.avg_acceptance_rounds?.sample_size">
            （样本 {{ data.avg_acceptance_rounds.sample_size }}）
          </template>
        </span>
      </div>
      <div class="stat-card">
        <span class="stat-label">返工率</span>
        <span class="stat-value tabular-nums">{{ pctText(data.rework_rate) }}</span>
        <span class="stat-sub">
          打回轮次 ÷ 验收总轮次
          <template v-if="data.rework_rate?.denominator">
            （{{ data.rework_rate.numerator }}/{{ data.rework_rate.denominator }}）
          </template>
        </span>
      </div>
    </section>

    <!-- N 次内通过率：与一次通过率的分母不同（只看已通过项目），分开摆 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">N 次内通过率</h3>
      </div>
      <p class="note tm-sub-note">
        分母是期内已通过的项目（一次通过率的分母是「期内提交的项目」，两者不同，别混）。
      </p>
      <div class="tm-n-grid">
        <div v-for="n in [2, 3]" :key="n" class="tm-n-item">
          <span class="stat-label">{{ n }} 次内通过</span>
          <span class="stat-value tabular-nums">{{ pctText(data.within_n_pass_rate?.[`n${n}`]) }}</span>
          <span class="stat-sub">
            <template v-if="data.within_n_pass_rate?.[`n${n}`]?.denominator">
              {{ data.within_n_pass_rate[`n${n}`].numerator }}/{{ data.within_n_pass_rate[`n${n}`].denominator }}
            </template>
            <template v-else>—</template>
          </span>
        </div>
      </div>
    </section>

    <!-- 其余口径 -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">其余口径</h3>
      </div>
      <table class="tm-table">
        <thead>
          <tr>
            <th scope="col">口径</th>
            <th scope="col" class="num">值</th>
            <th scope="col">说明</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>在手项目数</td>
            <td class="num tabular-nums">{{ data.in_hand_projects?.value ?? '—' }}</td>
            <td>期末（窗口止）仍在手的接手记录</td>
          </tr>
          <tr>
            <td>被打回轮次</td>
            <td class="num tabular-nums">{{ data.blocked_rounds_count?.value ?? '—' }}</td>
            <td>按打回时间落在期内计</td>
          </tr>
          <tr>
            <td>研发被打回次数</td>
            <td class="num tabular-nums">{{ data.dev_reject_counts?.value ?? '—' }}</td>
            <td>只算责任归属为「研发」的；接手人不背前任轮次</td>
          </tr>
          <tr>
            <td>返工周期</td>
            <td class="num tabular-nums">{{ daysText(data.rework_cycle?.value) }}</td>
            <td>
              打回到下一轮提交的中位天数
              <template v-if="data.rework_cycle?.sample_size">
                （样本 {{ data.rework_cycle.sample_size }}）
              </template>
            </td>
          </tr>
          <tr>
            <td>修复时长中位数</td>
            <td class="num tabular-nums">{{ fixMedianText }}</td>
            <td>按严重度分列，见下表</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 打回问题数（按严重度） -->
    <section class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">打回问题数（按严重度）</h3>
      </div>
      <div v-if="!severityRows.length" class="empty-line">这段时间没有打回问题。</div>
      <table v-else class="tm-table">
        <thead>
          <tr>
            <th scope="col">严重度</th>
            <th scope="col" class="num">问题数</th>
            <th scope="col" class="num">修复中位数</th>
            <th scope="col" class="num">修复 P90</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in severityRows" :key="row.severity">
            <td>{{ row.severity }}</td>
            <td class="num tabular-nums">{{ row.count }}</td>
            <td class="num tabular-nums">{{ daysText(row.median_days) }}</td>
            <td class="num tabular-nums">{{ daysText(row.p90_days) }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 接手数按人分列：团队层可以有分布（不是排名） -->
    <section v-if="devRows.length" class="pm-card">
      <div class="pm-card-head">
        <h3 class="pm-card-title">接手数分布</h3>
      </div>
      <p class="note tm-sub-note">团队层可以看分布；个人层只给事实清单，不出比率、不排名。</p>
      <table class="tm-table">
        <thead>
          <tr>
            <th scope="col">成员</th>
            <th scope="col" class="num">接手数</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in devRows" :key="row.name">
            <td>{{ row.name }}</td>
            <td class="num tabular-nums">{{ row.count }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <p class="note tm-foot-note">
      团队层出比率，个人层只出可下钻的事实清单（不带比率、不排名）。
      全部口径见 <code>docs/11-caliber-v1.md</code>。
    </p>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import api from '../../api/index.js'
import { errorText } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'

const loading = ref(false)
const error = ref(null)

const data = ref({})
const form = reactive({ start: null, end: null })
/** 已生效的窗口（与表单分开：点「统计」才生效） */
const applied = ref({ start: null, end: null })

const windowText = computed(() => {
  const w = data.value.window
  if (!w) return '—'
  return `${formatDateTime(w.start)} 至 ${formatDateTime(w.end)}`
})

const severityRows = computed(() => {
  const counts = data.value.reject_issue_counts || {}
  const fix = data.value.fix_duration?.by_severity || {}
  const sevs = [...new Set([...Object.keys(counts), ...Object.keys(fix)])]
  return sevs.map((sev) => ({
    severity: sev,
    count: counts[sev] ?? 0,
    median_days: fix[sev]?.median_days ?? null,
    p90_days: fix[sev]?.p90_days ?? null,
  }))
})

const devRows = computed(() =>
  Object.entries(data.value.assignment_count?.by_dev || {}).map(([name, count]) => ({
    name,
    count,
  }))
)

const fixMedianText = computed(() => {
  const by = data.value.fix_duration?.by_severity || {}
  const vals = Object.values(by)
  if (!vals.length) return '—'
  // 多档严重度时不给单一数字（口径表是分列的，混成一个会失真）
  if (vals.length === 1) return `${Number(vals[0].median_days).toFixed(1)} 天`
  return '分列见下'
})

function numText(v) {
  return v == null ? '—' : Number(v).toFixed(2)
}

function pctText(m) {
  if (!m || m.value == null) return '—'
  return `${Math.round(m.value * 100)}%`
}

function daysText(v) {
  return v == null ? '—' : `${Number(v).toFixed(1)} 天`
}

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.teamMetrics(applied.value.start, applied.value.end)
  } catch (e) {
    error.value = e
  } finally {
    loading.value = false
  }
}

function applyWindow() {
  if (form.start && form.end && form.start > form.end) {
    error.value = new Error('开始日期不能晚于结束日期')
    return
  }
  error.value = null
  applied.value = { start: form.start, end: form.end }
  load()
}

function resetWindow() {
  form.start = null
  form.end = null
  applied.value = { start: null, end: null }
  load()
}

onMounted(load)
</script>

<style scoped>
.tm-window {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-12);
}
.tm-date {
  width: 11rem;
}
.tm-dash {
  color: var(--pm-ink-soft);
  font-size: var(--pm-text-body);
}
.tm-note {
  margin: 0 0 var(--pm-gap-16);
  line-height: 1.6;
}
.tm-sub-note {
  margin: 0 0 var(--pm-gap-12);
  line-height: 1.6;
}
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
  line-height: 1.5;
}
.tm-n-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--pm-gap-12);
}
.tm-n-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--pm-gap-12) var(--pm-gap-16);
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
}
.tm-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--pm-text-body);
}
.tm-table th,
.tm-table td {
  padding: 8px 10px;
  text-align: left;
  border-bottom: 1px solid var(--pm-line);
}
.tm-table th {
  font-size: var(--pm-text-caption);
  font-weight: 500;
  color: var(--pm-ink-soft);
}
.tm-table .num {
  text-align: right;
}
.empty-line {
  padding: var(--pm-gap-12) 0;
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
}
.tm-foot-note {
  margin: var(--pm-gap-16) 0 0;
  line-height: 1.6;
}
@media (max-width: 980px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .tm-n-grid {
    grid-template-columns: 1fr;
  }
}
</style>
