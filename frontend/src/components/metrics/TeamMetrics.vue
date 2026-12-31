<template>
  <div>
    <div v-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <YzButton @click="load">重试</YzButton>
    </div>

    <!-- 窗口选择：口径是「期间」指标，不给窗口就没有分母。
         默认后端按本季度算，这里显式摆出来让人知道正在看哪一段。
         前面的「统计区间」标签不是装饰 —— 没有它，两个日期框不知道
         摆出来是干什么的（跟上面的筛选器长得不一样，位置也靠近 KPI 卡）。
         日期触发器的宽度挂在包裹层（YzDatePicker 的根不渲染 DOM）。 -->
    <div class="yz-toolbar tm-window">
      <span class="yz-filter-item__label tm-window-label">统计区间</span>
      <div class="tm-date">
        <YzDatePicker
          v-model:formatted-value="form.start"
          mode="date"
          placeholder="开始日期"
          aria-label="统计开始日期"
        />
      </div>
      <span class="tm-dash" aria-hidden="true">至</span>
      <div class="tm-date">
        <YzDatePicker
          v-model:formatted-value="form.end"
          mode="date"
          placeholder="结束日期"
          aria-label="统计结束日期"
        />
      </div>
      <YzButton variant="primary" :loading="loading" @click="applyWindow">按这段时间统计</YzButton>
      <YzButton :disabled="loading" @click="resetWindow">回到本季度</YzButton>
    </div>

    <p class="yz-note tm-note">
      口径版本 <span class="mono-code">{{ data.caliber_version || 'v1' }}</span> ·
      计算于 {{ formatDateTime(data.computed_at) }} ·
      统计区间 {{ windowText }}
    </p>

    <!-- 换窗口是「整份数字重算」：遮罩盖住旧数字，不让两段窗口的读数混在一屏里比较。 -->
    <YzSpinner :show="loading" label="正在加载团队指标">
      <!-- 核心三指标：接手数 / 一次通过率 / 平均验收轮次（T5 的验收标准） -->
      <section class="bento" aria-label="团队核心指标">
        <BentoCard
          label="接手数"
          :value="data.assignment_count?.value ?? '—'"
          sub="期内新建立的接手记录"
        />
        <BentoCard
          label="一次通过率"
          :value="pctText(data.first_pass_rate)"
          :sub="firstPassSub"
          hero
          tone="accent"
          :progress="data.first_pass_rate?.value ?? null"
        />
        <BentoCard
          label="平均验收轮次"
          :value="numText(data.avg_acceptance_rounds?.value)"
          :sub="roundsSub"
        />
        <BentoCard
          label="返工率"
          :value="pctText(data.rework_rate)"
          :sub="reworkSub"
          :tone="(data.rework_rate?.value ?? 0) > 0 ? 'warn' : 'plain'"
          :progress="data.rework_rate?.value ?? null"
        />
      </section>

      <!-- N 次内通过率：与一次通过率的分母不同（只看已通过项目），分开摆 -->
      <section class="yz-card tm-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">N 次内通过率</h3>
        </div>
        <div class="yz-card__body">
          <p class="yz-note tm-sub-note">
            分母是期内已通过的项目（一次通过率的分母是「期内提交的项目」，两者不同，别混）。
          </p>
          <div class="tm-n-grid">
            <BentoCard
              v-for="n in [2, 3]"
              :key="n"
              :label="`${n} 次内通过`"
              :value="pctText(data.within_n_pass_rate?.[`n${n}`])"
              :sub="withinNSub(n)"
              tone="done"
              :progress="data.within_n_pass_rate?.[`n${n}`]?.value ?? null"
            />
          </div>
        </div>
      </section>

      <!-- 其余口径 -->
      <section class="yz-card tm-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">其余口径</h3>
        </div>
        <div class="yz-card__body">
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
                <td class="cell-main">在手项目数</td>
                <td class="num tabular-nums">{{ data.in_hand_projects?.value ?? '—' }}</td>
                <td class="cell-note">期末（窗口止）仍在手的接手记录</td>
              </tr>
              <tr>
                <td class="cell-main">被打回轮次</td>
                <td class="num tabular-nums">{{ data.blocked_rounds_count?.value ?? '—' }}</td>
                <td class="cell-note">按打回时间落在期内计</td>
              </tr>
              <tr>
                <td class="cell-main">研发被打回次数</td>
                <td class="num tabular-nums">{{ data.dev_reject_counts?.value ?? '—' }}</td>
                <td class="cell-note">只算责任归属为「研发」的；接手人不背前任轮次</td>
              </tr>
              <tr>
                <td class="cell-main">返工周期</td>
                <td class="num tabular-nums">{{ daysText(data.rework_cycle?.value) }}</td>
                <td class="cell-note">
                  打回到下一轮提交的中位天数
                  <template v-if="data.rework_cycle?.sample_size">
                    （样本 {{ data.rework_cycle.sample_size }}）
                  </template>
                </td>
              </tr>
              <tr>
                <td class="cell-main">修复时长中位数</td>
                <td class="num tabular-nums">{{ fixMedianText }}</td>
                <td class="cell-note">按严重度分列，见下表</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 打回问题数（按严重度） -->
      <section class="yz-card tm-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">打回问题数（按严重度）</h3>
        </div>
        <div class="yz-card__body">
          <!-- 空状态只在拿到过数据之后才出：接口还没回来时 data 是 {}，
               那时候说「没有打回问题」是把「正在加载」说成了「一条都没有」。 -->
          <YzEmpty
            v-if="loaded && !severityRows.length"
            title="这段时间没有打回问题"
            description="换一段统计区间能看到别的时段的打回问题。"
          />
          <table v-else-if="severityRows.length" class="tm-table">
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
                <td class="cell-main">{{ row.severity }}</td>
                <td class="num tabular-nums">{{ row.count }}</td>
                <td class="num tabular-nums">{{ daysText(row.median_days) }}</td>
                <td class="num tabular-nums">{{ daysText(row.p90_days) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 接手数按人分列：团队层可以有分布（不是排名） -->
      <section v-if="devRows.length" class="yz-card tm-panel">
        <div class="yz-card__head">
          <h3 class="yz-card__title">接手数分布</h3>
        </div>
        <div class="yz-card__body">
          <p class="yz-note tm-sub-note">团队层可以看分布；个人层只给事实清单，不出比率、不排名。</p>
          <table class="tm-table">
            <thead>
              <tr>
                <th scope="col">成员</th>
                <th scope="col" class="num">接手数</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in devRows" :key="row.name">
                <td class="cell-main">{{ row.name }}</td>
                <td class="num tabular-nums">{{ row.count }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </YzSpinner>

    <p class="yz-note tm-foot-note">
      团队层出比率，个人层只出可下钻的事实清单（不带比率、不排名）。
      全部口径见 <code>docs/11-caliber-v1.md</code>。
    </p>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import api from '../../api/index.js'
import BentoCard from './BentoCard.vue'
import YzButton from '../ui/YzButton.vue'
import YzDatePicker from '../ui/YzDatePicker.vue'
import YzEmpty from '../ui/YzEmpty.vue'
import YzSpinner from '../ui/YzSpinner.vue'
import { errorText } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'

const loading = ref(false)
const error = ref(null)
/** 拿到过一次数据：空状态要等它为真，否则加载中的空对象会被读成「没有数据」 */
const loaded = ref(false)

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

/**
 * Bento 卡的副标题是纯字符串属性（不是插槽），所以口径说明在这里拼好。
 * 分母 / 样本量仍然来自同一份 data —— 不硬编码。
 */
const firstPassSub = computed(() => {
  const m = data.value.first_pass_rate
  const base = '第一轮就过的项目 ÷ 期内提交的项目'
  return m?.denominator ? `${base}（${m.numerator}/${m.denominator}）` : base
})

const roundsSub = computed(() => {
  const m = data.value.avg_acceptance_rounds
  return m?.sample_size ? `只统计已通过项目（样本 ${m.sample_size}）` : '只统计已通过项目'
})

const reworkSub = computed(() => {
  const m = data.value.rework_rate
  const base = '打回轮次 ÷ 验收总轮次'
  return m?.denominator ? `${base}（${m.numerator}/${m.denominator}）` : base
})

/** 「N 次内通过」的副标题：分母（已通过项目数）与分子都来自同一份数据。 */
function withinNSub(n) {
  const m = data.value.within_n_pass_rate?.[`n${n}`]
  return m?.denominator ? `${m.numerator}/${m.denominator}` : '—'
}

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.teamMetrics(applied.value.start, applied.value.end)
    loaded.value = true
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
  margin-bottom: 0.75rem;
}
/* 「统计区间」标签与工具条里的控件垂直居中 */
.tm-window-label {
  align-self: center;
}
.tm-date {
  width: 11rem;
}
/* 宽度落在触发器上：YzDatePicker 的根只是 inline-flex 容器（不渲染 DOM 的 Reka Root），
   包裹层给宽度时触发器默认只按 min-width 撑。 */
.tm-date :deep(.yz-date__trigger) {
  width: 100%;
}
.tm-dash {
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-body);
}
.tm-note {
  margin: 0 0 1rem;
  line-height: 1.6;
}
.tm-sub-note {
  margin: 0 0 0.75rem;
  line-height: 1.6;
}
.tm-panel {
  margin-bottom: 0.75rem;
}
/* 口径版本是机器串：等宽让 v1 / v2 的字宽对齐，读起来是「版本号」不是「文案」 */
.mono-code {
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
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
.tm-n-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.75rem;
}
.tm-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--yz-text-body);
}
.tm-table th,
.tm-table td {
  padding: 0.5rem 0.625rem;
  text-align: left;
  border-bottom: 1px solid var(--yz-line);
}
.tm-table tbody tr:last-child td {
  border-bottom: 0;
}
.tm-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--yz-sunken);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  color: var(--yz-ink-soft);
  white-space: nowrap;
}
.tm-table tbody tr:hover td {
  background: var(--yz-hover);
}
.tm-table .num {
  text-align: right;
}
.cell-main {
  font-weight: 500;
}
/* 「说明」列是口径注解，不是数据：降一档字色，别和左边两列抢 */
.cell-note {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.tm-foot-note {
  margin: 1rem 0 0;
  line-height: 1.6;
}
@media (max-width: 980px) {
  .bento {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .tm-n-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 560px) {
  .bento {
    grid-template-columns: minmax(0, 1fr);
  }
  .tm-date {
    flex: 1;
    width: auto;
  }
}
</style>
