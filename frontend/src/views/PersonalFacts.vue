<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">个人记录</h2>
        <p class="pm-page-sub">这里只列这个人做过什么，不打分、不排名。</p>
      </div>
    </header>

    <div class="inline-form filter-card personal-toolbar" role="search" aria-label="个人记录筛选">
      <div class="personal-pick">
        <span class="field-label">成员</span>
        <n-select
          aria-label="选成员"
          :value="userId || null"
          :options="memberOptions"
          filterable
          placeholder="选一个成员"
          class="personal-select"
          @update:value="onPick"
        />
      </div>
      <n-button :loading="loading" :disabled="!userId || loading" @click="load">刷新</n-button>
      <span v-if="windowText" class="note personal-window">
        统计窗口 <span class="tabular-nums">{{ windowText }}</span>
      </span>
    </div>

    <div v-if="error" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <div v-if="!userId" class="pm-card">
      <EmptyState
        title="选一个人看他的记录"
        description="只列做过什么，不打分、不排名。"
      />
    </div>

    <template v-else-if="personal">
      <div class="personal-head">
        <div class="cell-person">
          <span class="cell-avatar cell-avatar--accent personal-avatar" aria-hidden="true">
            {{ memberInitial(personal.user?.name) }}
          </span>
          <div class="personal-id">
            <div class="personal-name">
              {{ personal.user?.name }}
              <span v-if="personal.small_sample" class="personal-sample">样本 &lt; 5，只给原始计数</span>
            </div>
            <div class="note personal-line">
              期内接手 <b class="tabular-nums">{{ personal.counts.assignments }}</b> 次 ·
              在办 <b class="tabular-nums">{{ personal.counts.in_hand }}</b> ·
              归属打回 <b class="tabular-nums">{{ personal.counts.rejects_attributed }}</b> 次
            </div>
          </div>
        </div>
      </div>

      <div class="kpi-strip">
        <div class="kpi pm-spotlight pm-glow-edge" @pointermove="onSpotlight">
          <span class="kpi-label">接手过</span>
          <span class="kpi-value">{{ personal.counts.assignments }}</span>
          <span class="kpi-sub">交接次数</span>
        </div>
        <div class="kpi pm-spotlight pm-glow-edge" @pointermove="onSpotlight">
          <span class="kpi-label">在办</span>
          <span class="kpi-value kpi-value--accent">{{ personal.counts.in_hand }}</span>
          <span class="kpi-sub">还没结束的</span>
        </div>
        <div class="kpi pm-spotlight pm-glow-edge" @pointermove="onSpotlight">
          <span class="kpi-label">被打回的</span>
          <span class="kpi-value">{{ personal.counts.rejects_attributed }}</span>
          <span class="kpi-sub">他接手的、算在他头上的</span>
        </div>
      </div>

      <div class="personal-section-head">
        <h3 class="pm-section-title">接手过哪些项目</h3>
        <span class="note">点一行或点「查看轮次」查看该项目的轮次明细</span>
      </div>
      <div class="table-panel">
      <vxe-table
        ref="factsTable"
        class="clickable-rows"
        show-overflow="title"
        :data="personal.facts"
        :height="factsHeight"
        empty-text="这个时间窗口内没有接手记录。"
        @cell-click="onFactClick"
      >
        <vxe-column field="project_name" title="项目" min-width="200">
          <template #default="{ row }">
            <span class="cell-main">{{ row.project_name }}</span>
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
            <span v-else class="note note--inline">—</span>
          </template>
        </vxe-column>
        <vxe-column title="操作" width="104">
          <template #default="{ row }">
            <n-button
              size="small"
              quaternary
              :aria-label="`查看 ${row.project_name} 的轮次明细`"
              @click.stop="toggleFact(row)"
            >
              {{ picked && picked.assignment_id === row.assignment_id ? '收起' : '查看轮次' }}
            </n-button>
          </template>
        </vxe-column>
      </vxe-table>
      </div>

      <!-- 点一行看原始记录：该项的轮次明细 -->
      <div v-if="picked" class="fact-detail">
        <h4>{{ picked.project_name }} 的验收轮次</h4>
        <div class="table-panel">
        <vxe-table
          :data="picked.rounds || []"
          show-overflow="title"
          empty-text="没有轮次记录。"
        >
          <vxe-column field="round_no" title="轮次" width="80" />
          <vxe-column field="result" title="结论" width="110">
            <template #default="{ row }">
              <span class="stage-pill" :class="`stage-pill--${row.result}`">{{ row.result }}</span>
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

      <h3 class="pm-section-title">打回明细</h3>
      <div class="table-panel">
      <vxe-table
        :data="personal.rejected_items || []"
        show-overflow="title"
        :height="rejectedHeight"
        empty-text="该时间窗口内没有归属到本人的打回问题。"
      >
        <vxe-column field="project_name" title="项目" min-width="200">
          <template #default="{ row }">
            <span class="cell-main">{{ row.project_name || '—' }}</span>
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
              class="prio-badge"
              :class="`pm-prio--${row.severity || 'P3'}`"
              :title="severityHint(row.severity)"
            >
              {{ row.severity || '—' }}
            </span>
          </template>
        </vxe-column>
        <vxe-column field="status" title="状态" width="118">
          <template #default="{ row }">
            <span class="stage-pill" :class="`stage-pill--${row.status}`">
              <i class="pm-dot" aria-hidden="true" />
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
  align-items: center;
  gap: var(--pm-gap-8) var(--pm-gap-12);
}
.personal-pick {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.personal-pick .field-label {
  margin: 0;
}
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
  gap: var(--pm-gap-16);
  flex-wrap: wrap;
  margin-bottom: var(--pm-gap-14);
  padding: var(--pm-gap-14) var(--pm-gap-16);
  background: var(--pm-ground);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-card);
  box-shadow: var(--pm-shadow-panel);
}
.personal-avatar {
  width: 36px;
  height: 36px;
  font-size: var(--pm-text-body);
}
.personal-id {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.personal-name {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  font-size: var(--pm-text-card-title);
  font-weight: 600;
  color: var(--pm-ink);
}
.personal-sample {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border-radius: 999px;
  background: var(--pm-layer);
  font-size: var(--pm-text-micro);
  font-weight: 500;
  color: var(--pm-ink-ghost);
}
.personal-line {
  margin: 0;
}
.personal-line b {
  color: var(--pm-ink);
  font-weight: 600;
}
.personal-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--pm-gap-12);
}
.personal-section-head .note {
  margin: 0;
}
.personal-section-head .pm-section-title {
  margin-bottom: var(--pm-gap-12);
}
.clickable-rows :deep(.vxe-body--row) {
  cursor: pointer;
}
.rounds-text {
  color: var(--pm-ink-soft);
}
.row-link {
  font-size: var(--pm-text-caption);
  color: var(--pm-accent);
  text-decoration: none;
}
.row-link:hover {
  text-decoration: underline;
}
.row-link:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 3px;
}
.fact-detail {
  margin-top: var(--pm-gap-12);
}
.fact-detail h4 {
  margin: 0 0 var(--pm-gap-8);
  font-size: var(--pm-text-body);
  font-weight: 600;
  color: var(--pm-ink);
}
</style>
