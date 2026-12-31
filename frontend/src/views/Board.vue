<template>
  <!-- 看板工作台：一个看板范围 + 两个视图（看板 / 表格）。
       视图读的是同一批工单；视图、筛选与范围都在 URL query 里（可分享、可后退）。
       2026-12-23 用户要求：看板的「概览」页签移除（只保留看板与表格）；
       老链接 ?view=overview / ?view=stats 不认，回落到默认的看板视图。

       2026-12-24（用户要求）：顶部原来那个「全部项目」范围下拉、刷新按钮和面包屑
       都删了，范围改成筛选条上的【空间】【项目】【负责人】三类过滤，默认落在
       当前账号所属第一个空间的第一个项目。 -->
  <div class="bl-page">
    <header class="bl-head">
      <div class="bl-head-top">
        <h2 id="page-title" class="bl-title">看板</h2>
      </div>

      <div class="bl-tabs-row">
        <nav class="bl-tabs" role="tablist" aria-label="看板视图">
          <button
            v-for="(t, i) in TABS"
            :key="t.key"
            :id="`board-tab-${t.key}`"
            :ref="(el) => setTabRef(el, i)"
            type="button"
            role="tab"
            class="bl-tab"
            :class="{ 'bl-tab--active': view === t.key }"
            :aria-selected="view === t.key"
            :tabindex="view === t.key ? 0 : -1"
            @click="setView(t.key)"
            @keydown="onTabKeydown($event, i)"
          >
            {{ t.label }}
          </button>
        </nav>
      </div>

      <YzFilterBar compact class="bl-filters">
        <button
          v-if="myWork"
          type="button"
          class="bl-tool-btn bl-mine"
          :class="{ 'bl-tool-btn--on': myScope === 'mine' }"
          :aria-pressed="myScope === 'mine'"
          :title="myWork.note"
          @click="toggleMine"
        >
          {{ myWork.label }}
          <span class="tabular-nums">{{ myWork.count }}</span>
        </button>

        <!-- 控件原语把 class 挂在内部元素上（外层不接收调用方的 class），
             所以宽度约束写在这层包裹上，回归脚本的 `.bl-search input` 也仍然命中。 -->
        <div class="bl-search">
          <YzInput
            v-model="filters.q"
            clearable
            placeholder="搜索编号 / 标题"
            aria-label="搜索卡片"
          />
        </div>

        <div class="yz-filter-item">
          <span class="yz-filter-item__label">空间</span>
          <div class="yz-filter-item__control bl-filter">
            <YzSelect
              v-model="spaceValue"
              placeholder="选择空间"
              aria-label="按空间筛选"
              :options="spaceOptions"
              :disabled="!mySpaces.length"
            />
          </div>
        </div>

        <div class="yz-filter-item">
          <span class="yz-filter-item__label">项目</span>
          <div class="yz-filter-item__control bl-filter bl-filter--project">
            <YzSelect
              v-model="scopeId"
              placeholder="选择项目"
              aria-label="按项目筛选"
              :options="projectOptions"
            />
          </div>
        </div>

        <div class="yz-filter-item">
          <span class="yz-filter-item__label">负责人</span>
          <div class="yz-filter-item__control bl-filter">
            <YzSelect
              v-model="filters.assignee"
              clearable
              filterable
              placeholder="全部负责人"
              aria-label="按负责人筛选"
              :options="assigneeOptions"
            />
          </div>
        </div>

        <span class="bl-count" aria-live="polite">
          <template v-if="hasFilter">筛选后 {{ rows.length }} / 共 {{ rawRows.length }} 张</template>
          <template v-else>共 {{ rawRows.length }} 张</template>
        </span>
        <span v-if="requirementFilterLabel" class="bl-hint">按需求筛选：{{ requirementFilterLabel }}</span>
        <button v-if="hasFilter" type="button" class="bl-tool-btn bl-tool-btn--on" @click="clearFilters">
          清空筛选
        </button>
        <span class="yz-filter-bar__spacer"></span>
        <SavedViews :config="savedViewConfig" :on-apply="applySavedView" />
        <YzButton variant="ghost" :loading="loading" @click="reload">
          <LucideRefreshCw :size="13" aria-hidden="true" />
          刷新
        </YzButton>
      </YzFilterBar>
    </header>

    <div class="bl-body" :class="{ 'bl-body--stale': loading && rows.length }" :aria-busy="loading ? 'true' : undefined">
      <div
        v-if="spacesReady && !spacesList.error.value && mySpaces.length === 0 && scopeId !== 'all'"
        class="bl-hint bl-scope-note"
      >
        尚未加入空间，当前显示全部项目。加入空间请联系管理员。
      </div>

      <!-- 当前空间下还没有项目：明确告诉用户这不是「卡片没了」，只是空间是空的 -->
      <div
        v-else-if="spacesReady && !spacesList.error.value && currentSpaceEmpty"
        class="bl-hint bl-scope-note bl-empty-space-note"
        role="status"
      >
        <span>空间「{{ currentSpaceName }}」里还没有项目，所以这里看不到卡片。其他项目下的工单在左上角「空间」切过去就能看到。</span>
      </div>

      <div v-if="error" class="bl-error" role="alert">
        <span class="bl-error-text">加载失败：{{ errorText(error) }}</span>
        <YzButton @click="reload">重试</YzButton>
      </div>

      <p v-else-if="loading && !rows.length" class="bl-state" role="status">
        正在加载看板…
      </p>

      <BanliBoard
        v-else-if="view === 'board'"
        :rows="rows"
        :pending-ids="pendingIds"
        :errors="cardErrors"
        :show-project="scopeId === 'all'"
        @open="openDetail"
        @add="openCreate"
        @advance="advance"
        @reject="openReject"
        @undo="openUndo"
        @defects="openDefects"
      />

      <BanliTable
        v-else
        :rows="tableRows"
        :show-project="scopeId === 'all'"
        :table-config="tableConfig"
        :table-id="tableId"
        @open="openDetail"
        @add="openCreate"
        @undo="openUndo"
        @config-change="saveTableConfig"
        @defects="openDefects"
      />
    </div>

    <FollowUpModal
      v-model:show="detailOpen"
      :item="currentItem"
      :project-name="currentItem?.project_name || ''"
      @changed="reload"
      @switch-item="onSwitchItem"
    />
    <CreateFollowUpModal
      v-model:show="createOpen"
      :default-project-id="createProjectId"
      :space-id="createSpaceId"
      :space-name="currentSpaceName"
      :space-projects="spaceProjects"
      :default-requirement-id="defaultRequirementId"
      @created="onCreated"
    />
    <UndoFollowUpModal v-model:show="undoModal" :target="undoTarget" @undone="reload" />
    <RejectFollowUpModal
      v-model:show="rejectOpen"
      :target="rejectTarget"
      @rejected="onRejected"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { LucideRefreshCw } from '@lucide/vue'
import api from '../api/index.js'
import { errorText, notify } from '../feedback.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useUndoFollowUp } from '../composables/useUndoFollowUp.js'
import { runTransition } from '../followUpState.js'
import BanliBoard from '../components/banli/BanliBoard.vue'
import BanliTable from '../components/banli/BanliTable.vue'
import FollowUpModal from '../components/FollowUpModal.vue'
import CreateFollowUpModal from '../components/CreateFollowUpModal.vue'
import UndoFollowUpModal from '../components/UndoFollowUpModal.vue'
import RejectFollowUpModal from '../components/RejectFollowUpModal.vue'
import { currentUser } from '../auth.js'
import SavedViews from '../components/SavedViews.vue'
import YzButton from '../components/ui/YzButton.vue'
import YzFilterBar from '../components/ui/YzFilterBar.vue'
import YzInput from '../components/ui/YzInput.vue'
import YzSelect from '../components/ui/YzSelect.vue'

const TABS = [
  { key: 'board', label: '看板' },
  { key: 'table', label: '表格' },
]

const route = useRoute()
const router = useRouter()

/** 视图在 URL query 里：/board?view=table & /board?project=<id> 都能直接分享 */
const view = computed(() =>
  TABS.some((t) => t.key === route.query.view) ? route.query.view : 'board',
)

// ---- 空间 / 项目：筛选条上的两类过滤，默认落在「我所属第一个空间的第一个项目」 ----
// 口径（用户定的）：
//   · 空间默认 = 当前账号所属的第一个空间；
//   · 项目默认 = 这个空间里的第一个项目；
//   · 换空间时项目跟着回到新空间的第一个项目（旧项目不在新空间里）。
// 不写进 URL 也能算出来，所以默认值不走「自动补写 query」：就地推出来，
// 用户选了以后才落 query（可分享、可后退）。
const spaceId = computed(() => {
  const q = String(route.query.space || '')
  if (q) return q
  // 链接里只带了 project 时（老链接 / 分享）：归到包含它的那个空间，
  // 不然上面显示的空间和下面的项目对不上。
  const p = String(route.query.project || '')
  if (p && p !== 'all') {
    const owner = mySpaces.value.find((s) => (s.projects || []).some((x) => x.id === p))
    if (owner) return owner.id
    // 项目不在我加入的空间里（比如从项目详情直接打开看板）：
    // 用项目自己的 space_id，避免页面上的空间与项目对不上
    const row = projects.value.find((x) => x.id === p)
    if (row?.space_id) return row.space_id
  }
  return mySpaces.value[0]?.id || ''
})

const spaceProjects = computed(() => {
  const sp = mySpaces.value.find((s) => s.id === spaceId.value)
  return sp ? sp.projects || [] : []
})

const scopeId = computed({
  get: () => {
    const p = String(route.query.project || '')
    if (p) return p
    return spaceProjects.value[0]?.id || 'all'
  },
  set: (v) => router.replace({ query: { ...route.query, project: v || undefined } }),
})

const spaceValue = computed({
  get: () => spaceId.value || null,
  set: (v) => {
    // 换空间：项目置空，由 scopeId 的计算回落到新空间的第一个项目
    const { project: _drop, ...rest } = route.query
    router.replace({ query: { ...rest, space: v || undefined } })
  },
})

function setView(key) {
  if (view.value === key) return
  router.replace({ query: { ...route.query, view: key } })
}

// 页签键盘导航（WAI-ARIA tabs pattern：左右方向键切换、Home/End 跳首尾）
const tabRefs = []
function setTabRef(el, i) {
  if (el) tabRefs[i] = el
}
function onTabKeydown(e, i) {
  const keys = { ArrowRight: 1, ArrowLeft: -1 }
  let target = null
  if (e.key in keys) target = (i + keys[e.key] + TABS.length) % TABS.length
  else if (e.key === 'Home') target = 0
  else if (e.key === 'End') target = TABS.length - 1
  if (target === null) return
  e.preventDefault()
  setView(TABS[target].key)
  tabRefs[target]?.focus()
}

// ---- 数据：同一看板范围的工单 + 我所在的空间 + 项目列表 + 单项目概览 ----

// 空间 / 项目的选项只取「我所属的空间」：普通成员不是管理员，拿不到空间页的数据
const spacesList = useAsyncList((signal) => api.mySpaces({ signal }))
const mySpaces = computed(() => spacesList.data.value || [])
// 空间没拿到之前不先发一笔「全部项目」的工单请求，免得首页闪一下全部数据
const spacesReady = computed(
  () => spacesList.data.value != null || Boolean(spacesList.error.value),
)

const rowsList = useAsyncList((signal) => {
  if (!spacesReady.value) return Promise.resolve([])
  // 范围两档，语义不混：
  //   · 选了单个项目 → 只要这个项目的工单；
  //   · 「本空间全部项目」→ 带 space_id，只要这个空间里项目的工单
  //     （以前这里不带任何参数，页头写「空间 A」、数据却是全库，范围对不上）；
  //   · 没加入任何空间时 → 才是不带参数的「全部」。
  if (scopeId.value !== 'all') {
    return api.followUps({ project_id: scopeId.value }, { signal })
  }
  return api.followUps(spaceId.value ? { space_id: spaceId.value } : {}, { signal })
})
const projectsList = useAsyncList((signal) => api.projects({ signal }))

// 项目 1:1 表格：选了具体项目时读它的配对表格（table_id 持久化配置），
// 行直接取同一批 rows（看板与表格同源，卡片与表格行按 id 一一对应）。
const tableState = useAsyncList((signal) =>
  scopeId.value === 'all' ? Promise.resolve(null) : api.projectTable(scopeId.value, { signal }),
)
const tableConfig = computed(() => tableState.data.value)
const tableId = computed(() => tableState.data.value?.id || '')
const tableRows = computed(() => rows.value)

async function saveTableConfig(cfg) {
  if (!tableId.value || scopeId.value === 'all') return
  try {
    await api.updateProjectTable(scopeId.value, cfg)
  } catch (e) {
    notify.error(e)
  }
}

const rawRows = computed(() => rowsList.data.value || [])
const projects = computed(() => projectsList.data.value || [])

// ---- 筛选（关键词 / 负责人）：视图共用，状态落在 URL query 上。
// 看板与表格不再是两套筛选，刷一下、发个链接，看到的是同一批卡片。
// 空间与项目不是「筛选到全部里再去掉」，它们是范围本身（scopeId / spaceId）。 ----
const FILTER_KEYS = ['q', 'assignee']

// q 是输入框：空值用 ''；assignee 是下拉：空值必须用 null，
// 传 '' 会被当成「已选中空字符串」而藏起 placeholder（看起来像个空白框）。
const filters = reactive({ q: '', assignee: null })
for (const k of FILTER_KEYS) {
  const v = route.query[k]
  filters[k] = v != null && v !== '' ? String(v) : k === 'assignee' ? null : ''
}

watch(filters, () => {
  const next = { ...route.query }
  for (const k of FILTER_KEYS) next[k] = filters[k] || undefined
  router.replace({ query: next })
})
watch(
  () => route.query,
  (rq) => {
    for (const k of FILTER_KEYS) {
      const v = String(rq[k] || '')
      const nextVal = v || (k === 'assignee' ? null : '')
      if (nextVal !== filters[k]) filters[k] = nextVal
    }
  },
)

const hasFilter = computed(
  () => FILTER_KEYS.some((k) => filters[k]) || myScope.value === 'mine' || Boolean(defaultRequirementId.value),
)

// ---- 「我的工作」：打开看板第一眼要看到的那几张 ----
// 为什么不能只靠「负责人」下拉：那是四个筛选里的一个，用户得先知道
// 自己叫什么、再开下拉、再选自己。各角色要看的不是同一批：
//   研发 = 自己负责且未做完；验收人 = 等自己确认的；PM/管理员 = 没人认领的。
// 用一个 ?mine=1 夹具表达，不新增接口，刷新 / 分享 / 后退都还在。
const myScope = computed(() => (route.query.mine === '1' ? 'mine' : ''))

const myScopeSpec = computed(() => {
  const role = currentUser.value?.role
  const id = currentUser.value?.user_id || currentUser.value?.id
  if (!role || !id) return null
  if (role === 'dev') {
    return { label: '我负责的', status: ['待处理', '处理中'], assigneeId: id, note: '你负责、还没做完的' }
  }
  if (role === 'qa') {
    return { label: '等我确认', status: ['待确认'], assigneeId: null, note: '研发说改好了，等你确认的' }
  }
  if (role === 'product') {
    return { label: '等我验收', status: ['待确认'], assigneeId: null, note: '研发说改好了，等你验收的' }
  }
  return { label: '没人认领', status: ['待处理'], assigneeId: '__none__', note: '还没人接手的' }
})

/** 命中数不受当前筛选影响：数字随筛选跳，用户就不信它了 */
const myWork = computed(() => {
  const spec = myScopeSpec.value
  if (!spec) return null
  const hit = rawRows.value.filter((r) => {
    if (!spec.status.includes(r.status)) return false
    if (spec.assigneeId === '__none__') return !r.assignee_id
    if (spec.assigneeId) return r.assignee_id === spec.assigneeId
    return true
  })
  // 命中 0 **也**露这个入口：恒为 0 的按钮不是摆设，而是一条信息 ——
  // 「现在没有等你确认的东西」。以前命中 0 就隐藏，用户根本不知道
  // 这个功能存在（尤其是测试 / 产品没有看板入口，只能从别处知道）。
  return { count: hit.length, note: spec.note, label: spec.label }
})

function toggleMine() {
  router.replace({ query: { ...route.query, mine: myScope.value ? undefined : '1' } })
}

function clearFilters() {
  filters.q = ''
  filters.assignee = null
  router.replace({ query: { ...route.query, mine: undefined, requirement: undefined } })
}

// ---- 保存视图 ----
// 存的是「怎么筛」而不是「筛出哪几行」：行会变，筛选条件才是可复用的。
// 连人名 / 空间名一起存，列表里不用反查 id 就能看懂这个视图是什么。
const savedViewConfig = computed(() => {
  const assigneeName =
    assigneeOptions.value.find((o) => o.value === filters.assignee)?.label || null
  const spaceName =
    mySpaces.value.find((s) => s.id === spaceId.value)?.name || null
  const projectName =
    spaceProjects.value.find((p) => p.id === scopeId.value)?.name || null
  return {
    q: filters.q || null,
    assignee: filters.assignee || null,
    assigneeName,
    space: spaceId.value || null,
    spaceName,
    project: scopeId.value === 'all' ? null : scopeId.value,
    projectName,
    mine: myScope.value === 'mine' ? '1' : null,
    view: view.value,
  }
})

/** 点视图：把 config 里的筛选回填成当前筛选，并把范围切到视图指定的范围。
 *
 * 只改 URL，不直接改 filters —— filters 变了会触发 watch(filters) 反向写回 URL，
 * 两边同时改就会互相覆盖（先写 URL 的那次带着旧的其它筛选，被 watch 冲掉）。
 * 只走 URL 这条路：URL 是唯一真相源，route.query 的 watcher 会把 filters 同步过来。
 */
function applySavedView(v) {
  const c = v.config || {}
  const next = { ...route.query }
  next.q = c.q || undefined
  next.assignee = c.assignee || undefined
  next.mine = c.mine || undefined
  next.view = c.view || undefined
  // 需求筛选是「从卡片点进来」的临时上下文，换视图时应该丢掉
  next.requirement = undefined
  if (c.space) {
    next.space = c.space
    next.project = c.project || undefined
  } else if (c.project) {
    next.project = c.project
  }
  router.replace({ query: next })
}

function uniqueOptions(key) {
  const seen = new Set()
  for (const r of rawRows.value) {
    const v = String(r[key] || '').trim()
    if (v) seen.add(v)
  }
  return [...seen].sort((a, b) => a.localeCompare(b, 'zh')).map((v) => ({ label: v, value: v }))
}

const assigneeOptions = computed(() => uniqueOptions('assignee_name'))

const rows = computed(() => {
  const kw = filters.q.trim().toLowerCase()
  const spec = myScope.value === 'mine' ? myScopeSpec.value : null
  return rawRows.value.filter((r) => {
    if (spec) {
      if (!spec.status.includes(r.status)) return false
      if (spec.assigneeId === '__none__') {
        if (r.assignee_id) return false
      } else if (spec.assigneeId && r.assignee_id !== spec.assigneeId) return false
    }
    if (kw && !`${r.code || ''} ${r.title || ''}`.toLowerCase().includes(kw)) return false
    if (filters.assignee && r.assignee_name !== filters.assignee) return false
    if (defaultRequirementId.value && r.requirement_id !== defaultRequirementId.value) return false
    return true
  })
})

const loading = computed(() => rowsList.loading.value || projectsList.loading.value || !spacesReady.value)
const error = computed(
  () =>
    rowsList.error.value ||
    projectsList.error.value ||
    spacesList.error.value ||
    null,
)

function reload() {
  // 返回 Promise：新建 / 纠错后要在数据落地之后再按 id 找行（否则 await 立刻返回、列表还是旧的）
  return Promise.all([
    rowsList.run(),
    projectsList.run(),
    tableState.run(),
  ])
}

spacesList.run()
onMounted(reload)
// 空间列表回来才发工单请求（见 rowsList 里的 spacesReady）
watch([spacesReady, scopeId, spaceId], reload)

const spaceOptions = computed(() => {
  const opts = mySpaces.value.map((s) => ({ label: s.name, value: s.id }))
  // 老链接带了空间 id 但不在我所属的空间里：补一个占位选项，避免下拉显示原始 UUID
  if (spaceId.value && spaceId.value !== 'all' && !opts.some((o) => o.value === spaceId.value)) {
    opts.push({ label: '链接里的空间（我未加入）', value: spaceId.value })
  }
  return opts
})

// 项目选项 = 当前空间里的项目（一个空间都没有时就露出全部项目，至少能用）；
// 「全部项目」留着，跨项目查看/处理卡片还得靠它。
const projectOptions = computed(() => {
  const inSpace = spaceProjects.value
  const list = inSpace.length ? inSpace : projects.value
  // 「全部」这一项的范围随空间变：选了空间就是「本空间全部项目」（请求带 space_id），
  // 没加入任何空间时才是真正的全部。标题写的就是取数的范围，不写含糊话。
  const allLabel = spaceId.value ? '本空间全部项目' : '全部项目'
  return [
    { label: allLabel, value: 'all' },
    ...(scopeId.value !== 'all' && list.length === 0
      ? [{ label: '（当前空间暂无其他项目）', value: '__empty__', disabled: true }]
      : []),
    ...list.map((p) => ({ label: p.name, value: p.id })),
    // 链接里的项目不属于当前空间时，至少把它作为选项补上，别在框里显示 UUID
    ...(scopeId.value !== 'all' && !list.some((p) => p.id === scopeId.value)
      ? [
          {
            label: projects.value.find((p) => p.id === scopeId.value)?.name || '链接里的项目',
            value: scopeId.value,
          },
        ]
      : []),
  ]
})

// ---- 详情弹窗 ----

const detailOpen = ref(false)
const detailRow = ref(null)
const currentItem = computed(
  () => rows.value.find((r) => r.id === detailRow.value?.id) || detailRow.value,
)

function openDetail(item) {
  detailRow.value = item
  detailOpen.value = true
}

/** 纠错生成新行后，详情弹窗切到新有效行（旧行已作废，再改会分叉） */
async function onSwitchItem(newId) {
  await reload()
  const hit = rawRows.value.find((r) => r.id === newId)
  if (hit) {
    detailRow.value = hit
  }
}

// ---- 缺陷入口：卡片就是需求，卡片上的「缺陷 N」就是这条需求的缺陷清单 ----

function openDefects(item) {
  // 卡片就是需求：按它挂的需求去缺陷页筛选。没挂需求的卡片（验收打回生成的）
  // 没有需求可筛，就直接去缺陷页的全部。
  if (!item?.requirement_id) {
    router.push({ path: '/defects' })
    return
  }
  router.push({ path: '/defects', query: { requirement: item.requirement_id } })
}

// ---- 新建卡片 ----

const createOpen = ref(false)

function openCreate() {
  // 点「添加卡片」只负责新建任务（初始状态「待处理」），建完不自动推进到任何下一阶段；
  // 后续开始处理 / 提交复验由用户点卡片或弹窗里的对应按钮触发。
  createOpen.value = true
}

const createProjectId = computed(() => (scopeId.value === 'all' ? '' : scopeId.value))
const defaultRequirementId = computed(() => String(route.query.requirement || ''))
const requirementFilterLabel = computed(() => {
  if (!defaultRequirementId.value) return ''
  const hit = rawRows.value.find((r) => r.requirement_id === defaultRequirementId.value)
  return hit?.requirement_title || ''
})
/** 当前看板的空间范围（「本空间全部项目」或选中具体项目所在的空间） */
const createSpaceId = computed(() => spaceId.value || '')
const currentSpaceName = computed(() => {
  const sp = mySpaces.value.find((s) => s.id === createSpaceId.value)
  return sp?.name || ''
})
/** 选了一个具体空间、但这个空间里一个项目都没有 */
const currentSpaceEmpty = computed(
  () => Boolean(spaceId.value) && spaceId.value !== 'all' && spaceProjects.value.length === 0,
)

async function onCreated(res) {
  const id = res?.follow_up_id || res?.id

  // 建好工单后留在看板：不自动弹详情弹窗，也不自动推进状态；
  // 只刷新数据让新卡片出现在「待处理」列。
  await spacesList.run()
  await projectsList.run()
  await rowsList.run()
  if (id && !rawRows.value.some((r) => r.id === id)) {
    // 当前的关键词 / 负责人 / 我的工作 / 需求筛选把新卡挡掉了：清掉筛选让用户能看到它
    clearFilters()
  }
}

// ---- 撤销上一次移动（拖错列 / 点错按钮都退得回来） ----
const { undoModal, undoTarget, openUndo } = useUndoFollowUp(() => reload())

// ---- 打回（复验不通过）：要写原因、要提醒重开次数 +1，所以走确认弹窗 ----
const rejectOpen = ref(false)
const rejectTarget = ref(null)

function openReject(item) {
  rejectTarget.value = item
  rejectOpen.value = true
}

async function onRejected() {
  await reload()
}

// ---- 状态推进（拖拽与卡片按钮共用一条命令路径） ----

const pendingIds = ref([])
const cardErrors = ref({})

async function advance(item, target) {
  if (!item || pendingIds.value.includes(item.id)) return
  pendingIds.value = [...pendingIds.value, item.id]
  try {
    await runTransition(item.status, target, api, item.id)
    if (cardErrors.value[item.id]) {
      const next = { ...cardErrors.value }
      delete next[item.id]
      cardErrors.value = next
    }
    notify.success(`${item.code || item.title} → ${target}`)
    await reload()
  } catch (e) {
    cardErrors.value = { ...cardErrors.value, [item.id]: errorText(e) }
    notify.error(e)
  } finally {
    pendingIds.value = pendingIds.value.filter((x) => x !== item.id)
  }
}
</script>

<style scoped>
/* 看板页是全站最宽的一页（.yz-main--board 不限宽、不留边），所以页头与内容
   自己控制左右留白。页头是 chrome（控件层），可以玻璃；列与卡片不透明。 */
.bl-page {
  min-height: 100%;
  color: var(--yz-ink);
}

.bl-head {
  position: sticky;
  top: 0;
  z-index: 10;
  padding: 0 1.5rem;
  background: var(--yz-glass-bg);
  border-bottom: 1px solid var(--yz-line);
  -webkit-backdrop-filter: blur(var(--yz-glass-blur)) saturate(1.4);
  backdrop-filter: blur(var(--yz-glass-blur)) saturate(1.4);
}

.bl-head-top {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-height: 3.25rem;
  padding-top: 0.5rem;
}

.bl-title {
  margin: 0;
  color: var(--yz-ink);
  font-size: var(--yz-text-page);
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: -0.02em;
}

.bl-tabs-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}

.bl-tabs {
  display: inline-flex;
  align-items: center;
  gap: 1.25rem;
}

.bl-tab {
  position: relative;
  height: 2.25rem;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--yz-ink-faint);
  font-size: var(--yz-text-sm);
  font-weight: 500;
  line-height: 1.4;
  cursor: pointer;
  transition: color var(--yz-dur) var(--yz-ease);
}
.bl-tab:hover {
  color: var(--yz-ink);
}
.bl-tab--active {
  color: var(--yz-accent);
  font-weight: 600;
}
/* 激活态下划线带一圈辉光：页签是全页唯一的「我在哪」信号，值得一个光点 */
.bl-tab--active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: var(--yz-accent);
  box-shadow: 0 0 12px var(--yz-glow-strong);
}

/* 筛选条的骨架（flex 布局、标签样式）由全局 .yz-filter-bar 提供，
   这里只留本页控件的具体宽度与内边距。 */
.bl-filters {
  padding: 0.625rem 0 0.75rem;
}
.bl-search {
  width: 13rem;
  max-width: 100%;
}
.bl-filter {
  width: 11.5rem;
  max-width: 100%;
}
.bl-filter--project {
  width: 13.5rem;
}
.bl-search :deep(.yz-input),
.bl-filter :deep(.yz-select),
.bl-filter :deep(.yz-select__trigger),
.bl-filter :deep(.yz-select__anchor) {
  width: 100%;
}

.bl-tool-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.25rem;
  height: var(--yz-control-h);
  padding: 0 0.625rem;
  border: 1px solid var(--yz-line-strong);
  border-radius: var(--yz-radius-control);
  background: var(--yz-card);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-sm);
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    border-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.bl-tool-btn:hover {
  background: var(--yz-hover);
  border-color: var(--yz-line-emphasis);
  color: var(--yz-ink);
}
.bl-tool-btn--on {
  background: var(--yz-selection-bg);
  border-color: var(--yz-selection-border);
  color: var(--yz-selection-text);
}

.bl-count {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.bl-hint {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  line-height: 1.5;
}

.bl-tools-spacer {
  flex: 1;
}

.bl-body {
  padding: 1rem 1.5rem 2rem;
}
/* 换空间 / 换项目时有在途请求：旧数据原地留着但压暗，
 * 否则页头已经是新项目、卡片还是旧的（台账里会直接导致「按错项目报进展」）。 */
.bl-body--stale > :not(.bl-scope-note):not(.bl-error) {
  opacity: 0.55;
  transition: opacity var(--yz-dur-slow) var(--yz-ease);
}

.bl-scope-note {
  margin: 0 0 0.75rem;
}
.bl-empty-space-note {
  padding: 0.5rem 0.75rem;
  border-radius: var(--yz-radius-control);
  background: var(--yz-accent-tint);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-sm);
}

.bl-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
  padding: 0.625rem 0.75rem;
  margin-bottom: 0.75rem;
  border: 1px solid var(--yz-danger-border);
  border-radius: var(--yz-radius-card);
  background: var(--yz-danger-tint);
  color: var(--yz-danger-strong);
  font-size: var(--yz-text-body);
}
.bl-error-text {
  flex: 1;
  min-width: 0;
}

.bl-state {
  margin: 0;
  padding: 1.25rem 0;
  color: var(--yz-ink-ghost);
}

@media (max-width: 640px) {
  .bl-head {
    padding: 0 1rem;
  }
  .bl-body {
    padding: 0.75rem 1rem 1.5rem;
  }
  /* 窄屏：标签隐藏（控件挤成两行时标签反而碍事），
     筛选项在全局 .yz-filter-bar--compact 里退化成竖排。 */
  .bl-filters :deep(.yz-filter-item__label) {
    display: none;
  }
  .bl-filters .bl-mine {
    order: -1;
  }
  .bl-search {
    width: 100%;
  }
  .bl-filter,
  .bl-filter--project {
    flex: 1 1 10rem;
    width: auto;
    min-width: 0;
  }
}
</style>
