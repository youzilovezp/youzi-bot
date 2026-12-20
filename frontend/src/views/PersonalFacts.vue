<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">个人事实清单</h2>
        <p class="pm-page-sub">个人层只出可下钻的事实清单，不出比率、不排名（口径表铁律）。</p>
      </div>
    </header>

    <div class="inline-form pm-toolbar">
      <div>
        <span class="field-label">成员</span>
        <n-select
          aria-label="选成员"
          :value="userId || null"
          :options="memberOptions"
          filterable
          placeholder="选一个成员"
          style="width: 220px"
          @update:value="onPick"
        />
      </div>
      <n-button :loading="loading" :disabled="!userId || loading" @click="load">刷新</n-button>
      <span v-if="windowText" class="note" style="margin: 0">
        统计窗口 <span class="tabular-nums">{{ windowText }}</span>
      </span>
    </div>

    <div v-if="error" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <div v-if="!userId" class="note">选一个成员查看事实清单。</div>

    <template v-else-if="personal">
      <div class="note personal-summary">
        <b>{{ personal.user?.name }}</b> · 期内接手
        <b class="tabular-nums">{{ personal.counts.assignments }}</b> 次 ·
        在办 <b class="tabular-nums">{{ personal.counts.in_hand }}</b> ·
        归属打回 <b class="tabular-nums">{{ personal.counts.rejects_attributed }}</b> 次
        <span v-if="personal.small_sample">（样本 &lt; 5，只给原始计数）</span>
      </div>

      <h3 class="pm-section-title">接手记录</h3>
      <div class="table-panel">
      <vxe-table
        ref="factsTable"
        show-overflow="title"
        :data="personal.facts"
        :height="factsHeight"
        empty-text="这个时间窗口内没有接手记录。"
        @cell-click="onFactClick"
      >
        <vxe-column field="project_name" title="项目" min-width="200" />
        <vxe-column field="role" title="角色" width="90" />
        <vxe-column
          field="assigned_at"
          title="接手时间"
          width="170"
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column field="ended_at" title="结束时间" width="170">
          <template #default="{ row }">
            {{ row.ended_at ? formatDateTime(row.ended_at) : '在办' }}
          </template>
        </vxe-column>
        <vxe-column title="轮次" min-width="200">
          <template #default="{ row }">
            <span v-if="row.rounds?.length" class="tabular-nums">{{ roundsText(row.rounds) }}</span>
            <span v-else class="note" style="margin: 0">—</span>
          </template>
        </vxe-column>
      </vxe-table>
      </div>

      <!-- 点一行看原始记录：该项的轮次明细 -->
      <div v-if="picked" class="fact-detail">
        <h4>轮次明细 · {{ picked.project_name }}</h4>
        <div class="table-panel">
        <vxe-table
          :data="picked.rounds || []"
          show-overflow="title"
          empty-text="没有轮次记录。"
        >
          <vxe-column field="round_no" title="轮次" width="80" />
          <vxe-column field="result" title="结论" width="110" />
          <vxe-column
            field="submitted_at"
            title="提交时间"
            min-width="180"
            :formatter="({ cellValue }) => formatDateTime(cellValue)"
          />
        </vxe-table>
        </div>
      </div>

      <h3 class="pm-section-title">归属打回明细（引入人口径）</h3>
      <div class="table-panel">
      <vxe-table
        :data="personal.rejected_items || []"
        show-overflow="title"
        :height="rejectedHeight"
        empty-text="该时间窗口内没有归属到本人的打回问题。"
      >
        <vxe-column field="title" title="工单" min-width="220" />
        <vxe-column field="severity" title="严重度" width="90" />
        <vxe-column field="status" title="状态" width="110" />
      </vxe-table>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { errorText, notify } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { tableHeightFor } from '../utils/tableHeight.js'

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

function onPick(v) {
  if (!v || v === userId.value) return
  router.push(`/personal/${v}`)
}

function onFactClick({ row }) {
  picked.value = row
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
      label: `${u.name}（${u.role}）`,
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
.personal-summary {
  margin: var(--pm-gap-4) 0 var(--pm-gap-20);
}
.fact-detail {
  margin-top: var(--pm-gap-12);
}
.fact-detail h4 {
  margin: 0 0 var(--pm-gap-6);
  font-size: var(--pm-text-body);
  font-weight: 500;
}
</style>
