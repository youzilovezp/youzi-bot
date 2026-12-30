<template>
  <div>
    <div v-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <YzButton @click="load">重试</YzButton>
    </div>

    <!--
      首次加载期间遮罩盖住整块：stats 的初值是 0，不遮的话用户会把
      「还在加载」读成「一条需求都没有」—— 那是错的结论，不是空状态。
      YzSpinner 自带 200ms 延迟，接口快的时候完全不闪。
    -->
    <YzSpinner :show="loading" label="正在加载需求统计">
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

      <p class="yz-note req-note">
        处理时长 = 需求标为「已完成」的时间 − 创建时间；打回 = 验收判「不通过」的次数；
        打回率 = 打回次数 ÷ 提交复验次数（{{ stats.submit_count }} 次）；
        打回问题 = 被打回的工单数（同一张只算一次）。
      </p>

      <section class="yz-card">
        <div class="yz-card__head">
          <h3 class="yz-card__title">各需求统计</h3>
          <YzButton :loading="loading" @click="load">刷新</YzButton>
        </div>
        <div class="yz-card__body">
          <!-- 空状态只在拿到过数据之后才出：接口还没回来时 rows 是空的，
               那时候说「还没有需求」是把「正在加载」说成了「一条都没有」。 -->
          <YzEmpty
            v-if="loaded && !rows.length"
            title="还没有需求"
            description="需求建出来之后，这里按条列出处理时长与打回次数。"
          />
          <table v-else-if="rows.length" class="req-table">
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
                <td class="cell-main">{{ r.title }}</td>
                <td>{{ r.project_name || '—' }}</td>
                <td>
                  <!-- 需求状态词表是「进行中 / 已完成」，与工单的「待处理 / 处理中 /
                       待确认 / 已关闭」不是同一套，不能复用工单的药丸修饰类 -->
                  <span class="yz-pill" :class="`yz-pill--${r.status}`">{{ r.status }}</span>
                </td>
                <td class="num tabular-nums">{{ r.handle_days == null ? '—' : r.handle_days }}</td>
                <td class="num tabular-nums">{{ r.reject_count }}</td>
                <td class="num tabular-nums">{{ r.rejected_issue_count }}</td>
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
import BentoCard from './BentoCard.vue'
import YzButton from '../ui/YzButton.vue'
import YzEmpty from '../ui/YzEmpty.vue'
import YzSpinner from '../ui/YzSpinner.vue'
import { errorText } from '../../feedback.js'

const loading = ref(false)
const error = ref(null)
/** 拿到过一次数据：空状态要等它为真，否则加载中的空数组会被读成「没有数据」 */
const loaded = ref(false)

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
.req-note {
  margin: 0 0 1rem;
  line-height: 1.6;
}
.req-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--yz-text-body);
}
.req-table th,
.req-table td {
  padding: 0.5rem 0.625rem;
  text-align: left;
  border-bottom: 1px solid var(--yz-line);
}
.req-table tbody tr:last-child td {
  border-bottom: 0;
}
/* 表头吸顶：表格在面板里滚，滚到表头时它不该滚走 */
.req-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--yz-sunken);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  color: var(--yz-ink-soft);
  white-space: nowrap;
}
.req-table tbody tr:hover td {
  background: var(--yz-hover);
}
.req-table .num {
  text-align: right;
}
.cell-main {
  font-weight: 500;
}
/* 需求状态药丸：词表是「进行中 / 已完成」，颜色复用状态药丸的两档语义 */
.yz-pill--进行中 {
  color: var(--yz-pill-active-fg);
  background: var(--yz-pill-active-bg);
}
.yz-pill--已完成 {
  color: var(--yz-pill-done-fg);
  background: var(--yz-pill-done-bg);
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
