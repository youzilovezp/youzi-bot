<template>
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">度量</h2>
        <p class="pm-page-sub">
          数据截止 <span class="tabular-nums">{{ formatDateTime(meta.computed_at) }}</span>
          <template v-if="windowText">
            ；统计范围 <b class="tabular-nums">{{ windowText }}</b>
            <span v-if="!windowPinned">（未指定，取本季度）</span>
          </template>
        </p>
      </div>
      <div class="pm-page-actions">
        <div class="segmented" role="group" aria-label="度量维度">
          <button
            type="button"
            class="seg-btn"
            :class="{ 'seg-btn--active': tab === 'team' }"
            :aria-pressed="tab === 'team'"
            @click="setTab('team')"
          >
            团队层
          </button>
          <button
            type="button"
            class="seg-btn"
            :class="{ 'seg-btn--active': tab === 'personal' }"
            :aria-pressed="tab === 'personal'"
            @click="setTab('personal')"
          >
            个人层
          </button>
        </div>
        <n-button :loading="activeLoading" @click="reload">刷新</n-button>
      </div>
    </header>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <!-- 团队层：核心四指标 + 过程指标 -->
    <div v-if="tab === 'team'">
      <div class="metric-group-title"><span>核心指标</span><i aria-hidden="true" /></div>
      <div class="team-grid">
        <n-card title="接手次数" class="metric-card">
          <div class="big stat-value metric-value">{{ team.assignment_count?.value ?? '—' }}</div>
          <div class="metric-chips">
            <span
              v-for="(v, k) in team.assignment_count?.by_dev || {}"
              :key="k"
              class="metric-chip tabular-nums"
            >
              <b>{{ k }}</b> {{ v }}
            </span>
            <span v-if="!Object.keys(team.assignment_count?.by_dev || {}).length" class="note metric-empty">暂无数据</span>
          </div>
          <div class="note metric-foot">这段时间项目换了多少次手。越多说明交接频繁</div>
        </n-card>
        <n-card title="一次就验收通过" class="metric-card">
          <div class="big stat-value metric-value">{{ formatPercent(team.first_pass_rate?.value) }}</div>
          <div class="note tabular-nums">
            {{ team.first_pass_rate?.numerator ?? 0 }} 个项目第一版就过，
            共 {{ team.first_pass_rate?.denominator ?? 0 }} 个
          </div>
          <!-- 后端写好的说明：分母为 0 时「—」和「0.0%」长得不一样，
               不显示这句话用户只能靠猜 -->
          <div v-if="team.first_pass_rate?.note" class="note">
            {{ team.first_pass_rate.note }}
          </div>
          <div class="note metric-foot">越高越好：大部分项目第一版就过，说明需求讲清楚了</div>
        </n-card>
        <n-card title="平均验收几轮" class="metric-card">
          <div class="big stat-value metric-value">
            {{ formatNumber(team.avg_acceptance_rounds?.value) }}
          </div>
          <div class="note tabular-nums">
            算了 {{ team.avg_acceptance_rounds?.sample_size ?? 0 }} 个已通过的项目
          </div>
          <div v-if="team.avg_acceptance_rounds?.note" class="note">
            {{ team.avg_acceptance_rounds.note }}
          </div>
          <div class="note metric-foot">越少越好：一轮就过说明验收顺畅</div>
        </n-card>
        <!-- 返工率：轮次维度（打回轮次 ÷ 验收总轮次），
             不是 1 − 一次通过率，一个项目被打回 2 次在这两个口径里算法不同 -->
        <n-card title="返工率" class="metric-card">
          <div class="big stat-value metric-value">{{ formatPercent(team.rework_rate?.value) }}</div>
          <div class="note tabular-nums">
            {{ team.rework_rate?.numerator ?? 0 }} 轮被打回，
            共验收了 {{ team.rework_rate?.denominator ?? 0 }} 轮
          </div>
          <div class="note metric-foot">越低越好：越低说明一次验收就过的比例高</div>
          <div class="note">跟「一次就验收通过」不是一回事：那个按项目算，这个按轮次算</div>
        </n-card>
      </div>

      <div class="metric-group-title"><span>过程指标</span><i aria-hidden="true" /></div>
      <div class="team-grid team-grid--tight">
        <!-- N 次内通过率：项目队列，分母是期内已通过项目数 -->
        <n-card title="几次内验收通过" class="metric-card">
          <div class="big stat-value metric-value">
            {{ formatPercent(team.within_n_pass_rate?.n2?.value) }}
          </div>
          <div class="metric-chips">
            <span class="metric-chip tabular-nums">
              2 轮内 {{ team.within_n_pass_rate?.n2?.numerator ?? 0 }} 个，
              共 {{ team.within_n_pass_rate?.n2?.denominator ?? 0 }} 个
            </span>
            <span class="metric-chip tabular-nums">
              3 轮内 {{ formatPercent(team.within_n_pass_rate?.n3?.value) }}
              （{{ team.within_n_pass_rate?.n3?.numerator ?? 0 }} 个，共
              {{ team.within_n_pass_rate?.n3?.denominator ?? 0 }} 个）
            </span>
          </div>
          <div class="note metric-foot">已有 {{ team.within_n_pass_rate?.n2?.denominator ?? 0 }} 个项目验收通过，其中多少个没超过两三轮</div>
        </n-card>
        <!-- docs/11 §3 其余口径：窗口各不相同，卡片上各说各的 -->
        <n-card title="还在做的项目" class="metric-card">
          <div class="big stat-value metric-value">{{ team.in_hand_projects?.value ?? '—' }}</div>
          <div class="note metric-foot">统计范围结束时还没验收完的项目</div>
        </n-card>
        <n-card title="被打回的轮次" class="metric-card">
          <div class="big stat-value metric-value">
            {{ team.blocked_rounds_count?.value ?? '—' }}
          </div>
          <div class="note metric-foot">有多少轮验收没过。越少说明质量越稳</div>
        </n-card>
        <n-card title="打回的问题数" class="metric-card">
          <div class="big stat-value metric-value">{{ rejectIssueTotal }}</div>
          <div class="metric-chips">
            <span
              v-for="[sev, cnt] in rejectIssueRows"
              :key="sev"
              class="metric-chip metric-chip--sev tabular-nums"
            >
              {{ sev }} <b>{{ cnt }}</b>
            </span>
            <span v-if="!rejectIssueRows.length" class="note metric-empty">—</span>
          </div>
          <div class="note metric-foot">打回时登记了多少个问题（不含后来被改掉的）</div>
        </n-card>
        <n-card title="研发被退回次数" class="metric-card">
          <div class="big stat-value metric-value">
            {{ team.dev_reject_counts?.value ?? '—' }}
          </div>
          <div class="metric-chips">
            <span
              v-for="(v, k) in team.dev_reject_counts?.by_dev || {}"
              :key="k"
              class="metric-chip tabular-nums"
            >
              <b>{{ k }}</b> {{ v }}
            </span>
            <span v-if="!Object.keys(team.dev_reject_counts?.by_dev || {}).length" class="note metric-empty">无</span>
          </div>
          <div class="note metric-foot">算在该研发头上、而且是他接手的那些</div>
        </n-card>
        <n-card title="修复时长" class="metric-card">
          <div class="fix-rows">
            <div
              v-for="(v, sev) in team.fix_duration?.by_severity || {}"
              :key="sev"
              class="fix-row tabular-nums"
            >
              <span class="prio-badge" :class="`pm-prio--${sev}`">{{ sev }}</span>
              <span class="fix-row-val">
                {{ formatNumber(v.median_days) }} / {{ formatNumber(v.p90_days) }} 天
              </span>
              <span class="note fix-row-n">n={{ v.sample_size }}</span>
            </div>
            <span v-if="!Object.keys(team.fix_duration?.by_severity || {}).length" class="note">
              {{ team.fix_duration?.note || '暂无已关闭的修复样本' }}
            </span>
          </div>
          <div class="note metric-foot">
            中位数 / 90 分位（天），按严重度分开。越短说明修得越快
          </div>
        </n-card>
        <n-card title="返工要等多久" class="metric-card">
          <div class="big stat-value metric-value">{{ formatDays(team.rework_cycle?.value) }}</div>
          <div class="note tabular-nums">
            看了 {{ team.rework_cycle?.sample_size ?? 0 }} 次打回
          </div>
          <div v-if="team.rework_cycle?.note" class="note">
            {{ team.rework_cycle.note }}
          </div>
          <div class="note metric-foot">被打回后到重新提交，中间隔了多久</div>
        </n-card>
      </div>

      <!-- 统计窗口与保存视图：口径的可复现配置，收进同一张卡片 -->
      <div class="pm-card metric-controls">
        <!-- 统计窗口：不填就是后端取的「本季度」，会随时间漂移。
             填了就是钉死一个区间，比率才可复现、可比较。 -->
        <div class="metric-controls-row">
          <h3 class="metric-controls-title">统计时间范围</h3>
          <div class="inline-form metric-inline">
            <div>
              <label class="field-label" for="metric-start">从</label>
              <n-input
                :input-props="{ id: 'metric-start' }"
                v-model:value="startInput"
                placeholder="如 2026-01-01"
                style="width: 150px"
                @blur="commitWindow"
                @keyup.enter="commitWindow"
              />
            </div>
            <div>
              <label class="field-label" for="metric-end">到</label>
              <n-input
                :input-props="{ id: 'metric-end' }"
                v-model:value="endInput"
                placeholder="如 2026-01-01"
                style="width: 150px"
                @blur="commitWindow"
                @keyup.enter="commitWindow"
              />
            </div>
            <div class="note metric-note">填好后按回车生效；清空就回到「本季度」。</div>
          </div>
        </div>

        <!-- 保存视图：存的是完整的可复现配置（tab + 时间窗口），
             不再只存 {tab} 那种空壳；列表可加载可删除 -->
        <div class="metric-controls-row">
          <h3 class="metric-controls-title">保存当前筛选</h3>
          <div class="inline-form metric-inline">
            <div>
              <label class="field-label" for="view-name">名字</label>
              <n-input
                :input-props="{ id: 'view-name' }"
                v-model:value="viewName"
                placeholder="如：本季度团队看板"
                style="width: 200px"
                maxlength="64"
              />
            </div>
            <n-button :loading="savingView" :disabled="savingView" @click="saveView">
              保存当前视图
            </n-button>
          </div>
          <div class="saved-views">
            <span class="note" style="margin: 0">已保存：</span>
            <template v-if="savedViews.length">
              <span v-for="v in savedViews" :key="v.id" class="saved-view">
                <n-button text size="small" @click="applyView(v)">{{ v.name }}</n-button>
                <n-tag size="small" :bordered="false">
                  {{ v.shared ? '团队' : '我的' }}
                </n-tag>
                <n-button text size="small" @click="removeView(v)">删除</n-button>
              </span>
            </template>
            <span v-else class="note" style="margin: 0">还没存过</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 个人层：事实清单，无比率无排名 -->
    <div v-else class="personal-view">
      <!-- 成员选择器（原来要手填成员 ID，得先查库才能看） -->
      <div class="inline-form filter-card personal-picker">
        <div>
          <span class="field-label">成员</span>
          <n-select
            aria-label="选成员"
            v-model:value="targetUserId"
            :options="memberOptions"
            filterable
            placeholder="选一个成员"
            style="width: 240px"
          />
        </div>
        <n-button
          type="primary"
          :loading="loadingPersonal"
          :disabled="!targetUserId || loadingPersonal"
          @click="loadPersonal"
        >
          看他的记录
        </n-button>
        <p class="note personal-picker-note">
          个人层只列事实：接手记录与打回明细，不打分、不排名。
        </p>
      </div>

      <div v-if="personalError" class="retry-bar" role="alert">
        <span>加载失败：{{ errorText(personalError) }}</span>
        <n-button size="small" @click="loadPersonal">重试</n-button>
      </div>

      <template v-if="personal">
        <div class="personal-head">
          <div class="cell-person">
            <span class="cell-avatar cell-avatar--accent personal-avatar" aria-hidden="true">
              {{ memberInitial(personal.user?.name) }}
            </span>
            <div class="personal-id">
              <div class="personal-name">
                {{ personal.user?.name }}
                <span v-if="personal.small_sample" class="personal-sample">
                  样本 &lt; 5，只给原始计数
                </span>
              </div>
              <div class="note personal-line">
                期内接手 <b class="tabular-nums">{{ personal.counts.assignments }}</b> 次 ·
                在办 <b class="tabular-nums">{{ personal.counts.in_hand }}</b> ·
                归属打回 <b class="tabular-nums">{{ personal.counts.rejects_attributed }}</b> 次
              </div>
            </div>
          </div>
          <router-link
            v-if="targetUserId"
            class="personal-link"
            :to="`/personal/${targetUserId}`"
          >
            在独立页打开（含轮次与打回明细）→
          </router-link>
        </div>

        <div class="kpi-strip">
          <div class="kpi">
            <span class="kpi-label">接手过</span>
            <span class="kpi-value">{{ personal.counts.assignments }}</span>
            <span class="kpi-sub">交接次数</span>
          </div>
          <div class="kpi">
            <span class="kpi-label">在办</span>
            <span class="kpi-value kpi-value--accent">{{ personal.counts.in_hand }}</span>
            <span class="kpi-sub">还没结束的</span>
          </div>
          <div class="kpi">
            <span class="kpi-label">被打回的</span>
            <span class="kpi-value">{{ personal.counts.rejects_attributed }}</span>
            <span class="kpi-sub">他接手的、算在他头上的</span>
          </div>
        </div>

        <div class="table-panel">
          <vxe-table
            ref="metricsFactsTable"
            show-overflow="title"
            :data="personal.facts"
            :height="factsHeight"
            empty-text="这个时间窗口内没有接手或打回事实。"
          >
            <vxe-column field="project_name" title="项目" min-width="240" />
            <vxe-column field="role" title="角色" width="96">
              <template #default="{ row }">{{ row.role || '—' }}</template>
            </vxe-column>
            <vxe-column field="assigned_at" title="接手时间" min-width="180">
              <template #default="{ row }">
                <span class="tabular-nums">{{ formatDateTime(row.assigned_at) }}</span>
              </template>
            </vxe-column>
            <vxe-column field="in_hand" title="在办" width="104">
              <template #default="{ row }">
                <span class="stage-pill" :class="row.in_hand ? 'stage-pill--待验收' : 'stage-pill--已结束'">
                  {{ row.in_hand ? '在办' : '已结束' }}
                </span>
              </template>
            </vxe-column>
          </vxe-table>
        </div>
      </template>
      <div v-else-if="!loadingPersonal" class="pm-card empty-state">
        <div class="empty-state-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="10" cy="7" r="3" />
            <path d="M4 16c.6-3 3-4.6 6-4.6s5.4 1.6 6 4.6" />
          </svg>
        </div>
        <p class="empty-state-title">选一个人看他的记录</p>
        <p class="empty-state-desc">在上方选一个人就会自动加载；也可点「看他的记录」刷新。</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime, formatDays, formatNumber, formatPercent } from '../utils/format.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import { currentUser } from '../auth.js'
import { ROLE_LABELS } from '../terms.js'

const route = useRoute()
const router = useRouter()

/** Tab 与选中的成员写 URL：刷新 / 返回都能回到同一处 */
const tab = computed({
  get: () => (route.query.tab === 'personal' ? 'personal' : 'team'),
  set: (v) => router.replace({ query: { ...route.query, tab: v } }),
})
function setTab(v) {
  tab.value = v
}
/** 当前登录用户的 id（/api/auth/me 给的是 user_id）。 */
const currentUserId = computed(
  () => currentUser.value?.user_id || currentUser.value?.id || null
)

const targetUserId = computed({
  // 没指定看谁时，默认看**自己**：个人层最高频的用法就是「我这段时间做了什么」。
  // 原来不填就空着，用户要先开下拉、找到自己、再选 —— 一步就能看完的事，
  // 偏要三步。
  //
  // 只有当「自己」这一层看不到时（不适用的情况由后端返回 403 处理），
  // 才落回空值让用户自己选。
  get: () => route.query.user || currentUserId.value || null,
  set: (v) => router.replace({ query: { ...route.query, user: v || undefined } }),
})

/**
 * 统计窗口：写进 URL 的是**用户指定的**窗口；不指定时后端取本季度，
 * 而本季度会随时间自己漂移 —— 所以「这个比率是哪段时间的」必须在界面上看得见。
 *
 * 存进保存视图的 config 后，应用视图时会把窗口一起回传，
 * 视图才是真的可复现（原来只存 tab，季度一换，旧的视图就静默指向新数据）。
 */
const windowStart = computed({
  get: () => route.query.start || '',
  set: (v) => router.replace({ query: { ...route.query, start: v || undefined } }),
})
const windowEnd = computed({
  get: () => route.query.end || '',
  set: (v) => router.replace({ query: { ...route.query, end: v || undefined } }),
})

/** 有没有指定窗口（没指定就是「后端取的默认窗口」） */
const windowPinned = computed(() => Boolean(windowStart.value && windowEnd.value))

/**
 * 窗口输入先在本地编辑，失焦 / 回车才写 URL。
 * 直接 v-model 到 URL 会在输入「2026-10-」时逐键发请求，后端 422 刷错误提示。
 */
const startInput = ref(windowStart.value)
const endInput = ref(windowEnd.value)

function parseWindowDate(v) {
  const t = String(v || '').trim()
  if (!t) return ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(t)) return null
  const [y, m, d] = t.split('-').map(Number)
  const dt = new Date(`${t}T00:00:00`)
  if (
    Number.isNaN(dt.getTime()) ||
    dt.getFullYear() !== y ||
    dt.getMonth() + 1 !== m ||
    dt.getDate() !== d
  ) {
    return null
  }
  return t
}

function commitWindow() {
  const s = parseWindowDate(startInput.value)
  const e = parseWindowDate(endInput.value)
  if (s === null || e === null) {
    notify.warning('日期格式应为 YYYY-MM-DD')
    return
  }
  if ((s && !e) || (!s && e)) {
    // 只填了一边：静默等待另一边，不打断输入；原来已有窗口时恢复原值
    if (windowPinned.value) {
      startInput.value = windowStart.value
      endInput.value = windowEnd.value
    }
    return
  }
  if (s === windowStart.value && e === windowEnd.value) return
  router.replace({
    query: { ...route.query, start: s || undefined, end: e || undefined },
  })
}

const team = ref({})
const meta = reactive({ caliber_version: '', computed_at: '' })

/** 打回问题数卡片：按 P0→P3 顺序展示 + 合计（后端按 severity 分组返回，键顺序不稳） */
const rejectIssueRows = computed(() => {
  const m = team.value?.reject_issue_counts || {}
  return ['P0', 'P1', 'P2', 'P3'].filter((k) => k in m).map((k) => [k, m[k]])
})
const rejectIssueTotal = computed(() =>
  rejectIssueRows.value.reduce((sum, [, c]) => sum + c, 0)
)

/** 窗口文字：给界面看的一段话 */
const windowText = computed(() => {
  const w = team.value?.window
  if (!w?.start || !w?.end) return ''
  return `${formatDateTime(w.start).slice(0, 10)} ~ ${formatDateTime(w.end).slice(0, 10)}`
})
const savedViews = ref([])
const viewName = ref('')
const personal = ref(null)
// 表格高度：行少贴合内容，行多封顶 560 内滚
const factsHeight = computed(() => tableHeightFor(personal.value?.facts))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置。
// 表格的数据是 personal.facts，所以盯 personal（换了个人，事实清单也换了）。
const { tableRef: metricsFactsTable } = useTableScroll(
  computed(() => personal.value?.facts),
  'metrics-facts'
)
const personalError = ref(null)
const loading = ref(false)
const loadingPersonal = ref(false)
const savingView = ref(false)
const loadError = ref(null)
const memberOptions = ref([])

async function load() {
  loading.value = true
  try {
    // 指定了窗口就带上：不带的话后端取本季度，窗口会随时间漂移
    const res = await api.teamMetrics(
      windowPinned.value ? windowStart.value : undefined,
      windowPinned.value ? windowEnd.value : undefined
    )
    team.value = res
    meta.caliber_version = res.caliber_version
    meta.computed_at = res.computed_at
    loadError.value = null
  } catch (e) {
    loadError.value = e
    notify.error(e)
  } finally {
    loading.value = false
  }
  try {
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    // 视图列表失败不影响看指标
    console.warn('保存视图加载失败', e)
  }
}

function reload() {
  load()
  if (tab.value === 'personal' && targetUserId.value) loadPersonal()
}

const activeLoading = computed(
  () => loading.value || (tab.value === 'personal' && loadingPersonal.value)
)

/** 成员列表：dev / pm / qa / lead 全部（个人层能看谁由后端权限决定） */

function memberInitial(name) {
  return String(name || '').trim().charAt(0) || '·'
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

let personalSeq = 0
async function loadPersonal() {
  const uid = targetUserId.value
  if (!uid) {
    personal.value = null
    personalError.value = null
    return
  }
  const mine = ++personalSeq
  loadingPersonal.value = true
  personalError.value = null
  try {
    const res = await api.personalFacts(uid)
    if (mine !== personalSeq) return
    personal.value = res
  } catch (e) {
    if (mine !== personalSeq) return
    personalError.value = e
    personal.value = null
    notify.error(e)
  } finally {
    if (mine === personalSeq) loadingPersonal.value = false
  }
}

/**
 * 保存的是完整可复现的配置：tab + 统计窗口 + 选中成员。
 *
 * 窗口是唯一决定数字含义的变量（docs/11 §1.5：窗口两种不可混用，
 * 看板必须标注用的是哪种），不存它，季度一换，旧的「本季度团队看板」
 * 就会静默指向新季度的数据 —— 名字还在，数字的含义已经变了。
 */
async function saveView() {
  const name = viewName.value.trim()
  if (!name) {
    notify.warning('视图名称不能为空')
    return
  }
  if (savingView.value) return
  savingView.value = true
  try {
    await api.createSavedView({
      name,
      scope: 'metric',
      config: {
        tab: tab.value,
        user: targetUserId.value || undefined,
        // 没指定窗口时存后端给的实际窗口（那是这个视图真正的口径），
        // 而不是存空 —— 否则视图重新打开还是「当前季度」，仍然不可复现。
        start: windowPinned.value ? windowStart.value : team.value?.window?.start || null,
        end: windowPinned.value ? windowEnd.value : team.value?.window?.end || null,
      },
    })
    viewName.value = ''
    notify.success('视图已保存')
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    notify.error(e)
  } finally {
    savingView.value = false
  }
}

/** 点已存视图：把保存的配置还原回来（不是只改个标签） */
function applyView(v) {
  const cfg = v.config || {}
  const query = { ...route.query }
  if (cfg.tab === 'personal') {
    query.tab = 'personal'
    if (cfg.user) query.user = cfg.user
    else delete query.user
  } else {
    query.tab = 'team'
  }
  // 窗口一起还原：视图要能复现当时的数字
  if (cfg.start && cfg.end) {
    query.start = cfg.start
    query.end = cfg.end
  } else {
    delete query.start
    delete query.end
  }
  router.replace({ query })
  notify.info(`已切到视图「${v.name}」`)
}

async function removeView(v) {
  const ok = await confirm({
    title: '删除保存视图？',
    content: `视图「${v.name}」删除后不可恢复。`,
    positiveText: '删除',
  })
  if (!ok) return
  try {
    await api.deleteSavedView(v.id)
    notify.success('视图已删除')
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    notify.error(e)
  }
}

onMounted(() => {
  load()
  loadMembers()
  if (tab.value === 'personal' && targetUserId.value) loadPersonal()
})

// 窗口变了要重拉：比率的口径由它决定
watch([windowStart, windowEnd], () => {
  startInput.value = windowStart.value
  endInput.value = windowEnd.value
  if (tab.value === 'team') load()
})

// 切层 / 换成员时加载对应数据：个人层不能继续展示上一个人的事实清单
watch([tab, targetUserId], ([t, uid]) => {
  if (t === 'personal') {
    personal.value = null
    personalError.value = null
    if (uid) loadPersonal()
  } else {
    load()
  }
})
</script>

<style scoped>
.big {
  font-size: 1.75rem;
  font-weight: 600;
  letter-spacing: -0.02em;
}
.metric-group-title {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
  margin: var(--pm-gap-4) 0 var(--pm-gap-10);
  font-size: var(--pm-text-caption);
  font-weight: 600;
  letter-spacing: 0.08em;
  color: var(--pm-ink-ghost);
}
.metric-group-title i {
  flex: 1;
  height: 1px;
  background: var(--pm-line);
}
.metric-group-title:not(:first-child) {
  margin-top: var(--pm-gap-24);
}
.team-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-12);
  align-items: stretch;
}
/* 过程指标 7 张卡：第一行 4 张、第二行 3 张，两行都铺满，不留半行空白 */
.team-grid--tight {
  grid-template-columns: repeat(12, minmax(0, 1fr));
}
.team-grid--tight > :deep(.n-card) {
  grid-column: span 3;
}
.team-grid--tight > :deep(.n-card:nth-child(n + 5)) {
  grid-column: span 4;
}
@media (max-width: 1100px) {
  .team-grid,
  .team-grid--tight {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .team-grid--tight > :deep(.n-card),
  .team-grid--tight > :deep(.n-card:nth-child(n + 5)) {
    grid-column: auto;
  }
}
@media (max-width: 640px) {
  .team-grid,
  .team-grid--tight {
    grid-template-columns: 1fr;
  }
}
.team-grid :deep(.n-card) {
  margin: 0;
  box-shadow: var(--pm-shadow-panel);
  border-radius: var(--pm-radius-card);
  height: 100%;
  transition: box-shadow var(--pm-dur) var(--pm-ease),
    border-color var(--pm-dur) var(--pm-ease),
    transform var(--pm-dur) var(--pm-ease);
}
.team-grid :deep(.n-card:hover) {
  border-color: var(--pm-line-strong);
  box-shadow: var(--pm-shadow-card-hover);
  transform: translateY(-1px);
}
.metric-card {
  height: 100%;
}
.team-grid :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.team-grid :deep(.n-card .note) {
  margin-bottom: var(--pm-gap-4);
}
.metric-value {
  margin: var(--pm-gap-6) 0 var(--pm-gap-4);
  line-height: 1.15;
  color: var(--pm-ink);
}
.metric-chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--pm-gap-4) var(--pm-gap-6);
  margin-bottom: var(--pm-gap-8);
  min-height: 22px;
}
.metric-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 22px;
  padding: 0 8px;
  border-radius: 999px;
  background: var(--pm-layer);
  font-size: var(--pm-text-caption);
  line-height: 1;
  color: var(--pm-ink-soft);
  white-space: nowrap;
}
.metric-chip b {
  font-weight: 600;
  color: var(--pm-ink);
}
.metric-chip--sev {
  background: var(--pm-surface);
  border: 1px solid var(--pm-line);
}
.metric-empty {
  margin: 0;
  align-self: center;
}
.metric-foot {
  margin-top: auto;
}
.fix-rows {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-6);
  margin: var(--pm-gap-6) 0 var(--pm-gap-8);
}
.fix-row {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  font-size: var(--pm-text-body);
  line-height: 1.4;
}
.fix-row-val {
  font-weight: 500;
  color: var(--pm-ink);
}
.fix-row-n {
  margin: 0 0 0 auto;
}
.prio-badge {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: var(--pm-text-micro);
  font-weight: 600;
  line-height: 1;
}
.metric-controls {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-14);
  margin-bottom: 0;
}
.metric-controls-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--pm-gap-8) var(--pm-gap-18);
}
.metric-controls-row + .metric-controls-row {
  padding-top: var(--pm-gap-14);
  border-top: 1px solid var(--pm-line-soft);
}
.metric-controls-title {
  margin: 0 0 6px;
  flex: 0 0 100%;
  font-size: var(--pm-text-caption);
  font-weight: 600;
  color: var(--pm-ink-ghost);
}
.metric-inline {
  margin-bottom: var(--pm-gap-12);
}
.metric-note {
  margin: 0;
  align-self: flex-end;
  padding-bottom: 6px;
}
.saved-views {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--pm-gap-8);
}
.saved-view {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-4);
}
.personal-picker {
  align-items: center;
}
.personal-picker-note {
  margin: 0 0 0 auto;
  align-self: center;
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
.personal-link {
  font-size: var(--pm-text-caption);
  color: var(--pm-accent);
  text-decoration: none;
  white-space: nowrap;
}
.personal-link:hover {
  text-decoration: underline;
}
</style>
