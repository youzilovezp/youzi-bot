<template>
  <div>
    <header class="yz-page-head">
      <div class="yz-page-head__main">
        <h2 id="page-title" class="yz-page-head__title">个人记录</h2>
        <p class="yz-page-head__sub">这里只列这个人做过什么，不打分、不排名。</p>
      </div>
    </header>

    <div class="yz-filter-card personal-toolbar" role="search" aria-label="个人记录筛选">
      <YzFilterBar>
        <div class="yz-filter-item">
          <span class="yz-filter-item__label">成员</span>
          <div class="yz-filter-item__control personal-select">
            <YzSelect
              aria-label="选成员"
              :model-value="userId || null"
              :options="memberOptions"
              filterable
              placeholder="选一个成员"
              @update:model-value="onPick"
            />
          </div>
        </div>
        <YzButton :loading="loading" :disabled="!userId || loading" @click="load">刷新</YzButton>
        <span v-if="windowText" class="yz-note personal-window">
          统计窗口 <span class="tabular-nums">{{ windowText }}</span>
        </span>
      </YzFilterBar>
    </div>

    <div v-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <YzButton size="sm" @click="load">重试</YzButton>
    </div>

    <div v-if="!userId" class="yz-card">
      <EmptyState
        title="选一个人看他的记录"
        description="只列做过什么，不打分、不排名。"
      />
    </div>

    <template v-else-if="personal">
      <div class="personal-head">
        <div class="personal-person">
          <span class="personal-avatar" aria-hidden="true">
            {{ memberInitial(personal.user?.name) }}
          </span>
          <div class="personal-id">
            <div class="personal-name">
              {{ personal.user?.name }}
              <span v-if="personal.small_sample" class="yz-pill yz-pill--plain">样本 &lt; 5，只给原始计数</span>
            </div>
            <p class="yz-note personal-line">
              期内接手 <b class="tabular-nums">{{ personal.counts.assignments }}</b> 次 ·
              在办 <b class="tabular-nums">{{ personal.counts.in_hand }}</b> ·
              归属打回 <b class="tabular-nums">{{ personal.counts.rejects_attributed }}</b> 次
            </p>
          </div>
        </div>
      </div>

      <div class="personal-kpi-strip">
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">接手过</span>
          <YzKpiNumber :value="personal.counts.assignments" />
          <span class="yz-kpi__sub">交接次数</span>
        </div>
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">在办</span>
          <YzKpiNumber :value="personal.counts.in_hand" tone="accent" />
          <span class="yz-kpi__sub">还没结束的</span>
        </div>
        <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
          <span class="yz-kpi__label">被打回的</span>
          <YzKpiNumber :value="personal.counts.rejects_attributed" />
          <span class="yz-kpi__sub">他接手的、算在他头上的</span>
        </div>
      </div>

      <div class="personal-section-head">
        <h3 class="yz-section-title">接手过哪些项目</h3>
        <span class="yz-note">点一行或点「查看轮次」查看该项目的轮次明细</span>
      </div>
      <div class="yz-table-panel">
        <vxe-table
          ref="factsTable"
          class="personal-clickable-rows yz-row-clickable"
          show-overflow="title"
          :data="personal.facts"
          :height="factsHeight"
          empty-text="这个时间窗口内没有接手记录。"
          @cell-click="onFactClick"
        >
          <vxe-column field="project_name" title="项目" min-width="200">
            <template #default="{ row }">
              <span class="personal-cell-main">{{ row.project_name }}</span>
            </template>
          </vxe-column>
          <vxe-column field="role" title="角色" width="90" />
          <vxe-column field="assigned_at" title="接手时间" width="170">
            <template #default="{ row }">
              <span class="tabular-nums">{{ formatDateTime(row.assigned_at) }}</span>
            </template>
          </vxe-column>
          <vxe-column field="ended_at" title="结束时间" width="170">
            <template #default="{ row }">
              <span class="tabular-nums">{{ row.ended_at ? formatDateTime(row.ended_at) : '在办' }}</span>
            </template>
          </vxe-column>
          <vxe-column title="轮次" min-width="200">
            <template #default="{ row }">
              <span v-if="row.rounds?.length" class="tabular-nums rounds-text">{{ roundsText(row.rounds) }}</span>
              <span v-else class="yz-note yz-note--inline">—</span>
            </template>
          </vxe-column>
          <vxe-column title="操作" width="104">
            <template #default="{ row }">
              <YzButton
                variant="ghost"
                :aria-label="`查看 ${row.project_name} 的轮次明细`"
                @click.stop="toggleFact(row)"
              >
                {{ picked && picked.assignment_id === row.assignment_id ? '收起' : '查看轮次' }}
              </YzButton>
            </template>
          </vxe-column>
        </vxe-table>
      </div>

      <!-- 点一行看原始记录：该项的轮次明细 -->
      <div v-if="picked" class="fact-detail">
        <h4>{{ picked.project_name }} 的验收轮次</h4>
        <div class="yz-table-panel">
          <vxe-table
            :data="picked.rounds || []"
            show-overflow="title"
            empty-text="没有轮次记录。"
          >
            <vxe-column field="round_no" title="轮次" width="80" />
            <vxe-column field="result" title="结论" width="110">
              <template #default="{ row }">
                <span class="yz-pill" :class="`yz-pill--${row.result}`">{{ row.result }}</span>
              </template>
            </vxe-column>
            <vxe-column field="submitted_at" title="提交时间" min-width="180">
              <template #default="{ row }">
                <span class="tabular-nums">{{ formatDateTime(row.submitted_at) }}</span>
              </template>
            </vxe-column>
          </vxe-table>
        </div>
      </div>

      <h3 class="yz-section-title personal-section-title">打回明细</h3>
      <div class="yz-table-panel">
        <vxe-table
          :data="personal.rejected_items || []"
          show-overflow="title"
          :height="rejectedHeight"
          empty-text="该时间窗口内没有归属到本人的打回问题。"
        >
          <vxe-column field="project_name" title="项目" min-width="200">
            <template #default="{ row }">
              <span class="personal-cell-main">{{ row.project_name || '—' }}</span>
            </template>
          </vxe-column>
          <vxe-column field="title" title="工单" min-width="230" />
          <vxe-column field="rejected_at" title="打回时间" width="180">
            <template #default="{ row }">
              <span class="tabular-nums">{{ formatDateTime(row.rejected_at) }}</span>
            </template>
          </vxe-column>
          <vxe-column field="severity" title="严重度" width="90">
            <template #default="{ row }">
              <span
                class="yz-pill"
                :class="`yz-pill--${row.severity || 'P3'}`"
                :title="severityHint(row.severity)"
              >
                {{ row.severity || '—' }}
              </span>
            </template>
          </vxe-column>
          <vxe-column field="status" title="状态" width="118">
            <template #default="{ row }">
              <span class="yz-pill" :class="`yz-pill--${row.status}`">
                <i class="yz-dot" :class="`yz-dot--${row.status}`" aria-hidden="true" />
                {{ row.status }}
              </span>
            </template>
          </vxe-column>
          <vxe-column title="操作" width="96">
            <template #default="{ row }">
              <router-link
                class="row-link"
                :to="{ path: '/board', query: { view: 'table', q: row.title } }"
              >
                查看工单
              </router-link>
            </template>
          </vxe-column>
        </vxe-table>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import EmptyState from '../components/EmptyState.vue'
import { useSpotlight } from '../composables/useSpotlight.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { ROLE_LABELS } from '../terms.js'
import { severityHint } from '../terms.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import YzButton from '../components/ui/YzButton.vue'
import YzFilterBar from '../components/ui/YzFilterBar.vue'
import YzKpiNumber from '../components/ui/YzKpiNumber.vue'
import YzSelect from '../components/ui/YzSelect.vue'

const { onPointerMove: onSpotlight } = useSpotlight()
const route = useRoute()
const router = useRouter()
const userId = computed(() => route.params.userId || '')

const memberOptions = ref([])
const loading = ref(false)
const error = ref(null)
const personal = ref(null)
const picked = ref(null)
// 表格高度：行少贴合内容，行多封顶 560 内滚
const factsHeight = computed(() => tableHeightFor(personal.value?.facts))
const rejectedHeight = computed(() => tableHeightFor(personal.value?.rejected_items))

// 表格滚动位置：离开页面再回来恢复到上次看的位置（按成员分开存）
const { tableRef: factsTable } = useTableScroll(
  computed(() => personal.value?.facts),
  computed(() => `personal-facts:${userId.value}`)
)

const windowText = computed(() => {
  const w = personal.value?.window
  if (!w?.start || !w?.end) return ''
  return `${formatDateTime(w.start).slice(0, 10)} ~ ${formatDateTime(w.end).slice(0, 10)}`
})

function roundsText(rounds) {
  return rounds.map((r) => `第${r.round_no}轮 ${r.result}`).join(' · ')
}

function memberInitial(name) {
  return String(name || '').trim().charAt(0) || '·'
}

function onPick(v) {
  if (!v || v === userId.value) return
  router.push(`/personal/${v}`)
}

function toggleFact(row) {
  picked.value =
    picked.value && picked.value.assignment_id === row.assignment_id ? null : row
}

function onFactClick({ row }) {
  toggleFact(row)
}

let seq = 0
async function load() {
  if (!userId.value) {
    personal.value = null
    return
  }
  const mine = ++seq
  loading.value = true
  try {
    const res = await api.personalFacts(userId.value)
    if (mine !== seq) return
    personal.value = res
    picked.value = null
    error.value = null
  } catch (e) {
    if (mine !== seq) return
    error.value = e
    personal.value = null
    notify.error(e)
  } finally {
    if (mine === seq) loading.value = false
  }
}

async function loadMembers() {
  try {
    const users = await api.users()
    memberOptions.value = users.map((u) => ({
      label: `${u.name}（${ROLE_LABELS[u.role] || u.role}）`,
      value: u.id,
    }))
  } catch (e) {
    console.warn('成员候选加载失败', e)
  }
}

watch(userId, () => load())

onMounted(() => {
  loadMembers()
  load()
})
</script>

<style scoped>
.personal-toolbar {
  margin-bottom: 1rem;
}
/* 宽度挂在包裹层：YzSelect 的根不渲染 DOM，class 落不到触发器上 */
.personal-select {
  width: 15rem;
  max-width: 100%;
}
.personal-window {
  margin: 0 0 0 auto;
}
@media (max-width: 640px) {
  .personal-pick {
    flex: 1 1 100%;
  }
  .personal-select {
    flex: 1;
    width: auto;
  }
  .personal-window {
    margin-left: 0;
  }
}

.personal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
  margin-bottom: 0.875rem;
  padding: 0.875rem 1rem;
  background: var(--yz-card);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  box-shadow: var(--yz-shadow-card);
}
.personal-person {
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
  min-width: 0;
}
/* 头像：强调色浅底 + 深字，不铺大面实色 */
.personal-avatar {
  display: grid;
  place-items: center;
  flex: none;
  width: 2.25rem;
  height: 2.25rem;
  border-radius: var(--yz-radius-card);
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
  font-size: var(--yz-text-body);
  font-weight: 600;
}
.personal-id {
  display: flex;
  flex-direction: column;
  gap: 0.1875rem;
  min-width: 0;
}
.personal-name {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: var(--yz-text-card-title);
  font-weight: 600;
  color: var(--yz-ink);
}
.personal-line {
  margin: 0;
}
.personal-line b {
  color: var(--yz-ink);
  font-weight: 600;
}

.personal-kpi-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 1rem;
}
@media (max-width: 720px) {
  .personal-kpi-strip {
    grid-template-columns: minmax(0, 1fr);
  }
}
.yz-kpi__value--accent {
  color: var(--yz-accent);
}

.personal-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}
.personal-section-head .yz-note {
  margin: 0;
}
/* 小节标题：与 KPI 拉开一档，靠上边距分组而不是加粗字号 */
.yz-section-title {
  margin: 0;
  font-size: var(--yz-text-title);
  font-weight: 600;
  color: var(--yz-ink);
}
.personal-section-title {
  margin: 1.25rem 0 0.75rem;
}

.personal-cell-main {
  font-weight: 500;
  color: var(--yz-ink);
}
/* 整行可点的表格：指针与悬停反馈走全局 .yz-row-clickable，这里不再重复定义。 */
/* 轮次结论三态（待验收 / 通过 / 打回）—— app.css 只定义了工单状态那四种，
   轮次结论的色调与验收页保持同一套说法 */
.yz-pill--待验收 {
  color: var(--yz-pill-pending-fg);
  background: var(--yz-pill-pending-bg);
}
.yz-pill--通过 {
  color: var(--yz-pill-done-fg);
  background: var(--yz-pill-done-bg);
}
.yz-pill--打回 {
  color: var(--yz-pill-danger-fg);
  background: var(--yz-pill-danger-bg);
}
.rounds-text {
  color: var(--yz-ink-soft);
}
.yz-note--inline {
  margin: 0;
}
.row-link {
  font-size: var(--yz-text-caption);
  color: var(--yz-accent);
  text-decoration: none;
}
.row-link:hover {
  text-decoration: underline;
}
.row-link:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: 0.1875rem;
}
.fact-detail {
  margin-top: 0.75rem;
}
.fact-detail h4 {
  margin: 0 0 0.5rem;
  font-size: var(--yz-text-body);
  font-weight: 600;
  color: var(--yz-ink);
}
</style>
