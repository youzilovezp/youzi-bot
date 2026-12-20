<template>
  <div>
    <h2 id="page-title">快速跟进工单</h2>

    <n-space style="margin-bottom: 12px">
      <n-button :type="view === 'board' ? 'primary' : 'default'" @click="setView('board')">
        看板视图
      </n-button>
      <n-button :type="view === 'table' ? 'primary' : 'default'" @click="setView('table')">
        表格视图
      </n-button>
      <n-button :loading="loading" @click="reload">刷新</n-button>
    </n-space>

    <div v-if="error" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <span v-if="stale" class="note" style="margin: 0">（当前显示的是上一次的数据）</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <div v-if="view === 'table'">
      <vxe-table
        ref="followUpsTableView"
        border
        show-overflow="title"
        :data="rows"
        height="480"
        :empty-text="emptyText"
        @cell-click="onCellClick"
      >
        <vxe-column field="code" title="编号" width="90" />
        <vxe-column field="title" title="标题" min-width="220" />
        <vxe-column field="severity" title="严重度" width="90" />
        <vxe-column field="status" title="状态" width="110" />
        <vxe-column field="responsibility" title="责任归属" width="110" />
        <vxe-column field="reopen_count" title="被打回次数（派生）" width="150" />
        <vxe-column title="操作" width="260">
          <template #default="{ row }">
            <div class="action-cell">
              <!-- 动作集合与看板、弹窗共用 followUpState.js 的 actionsFor，
                   三处不能各写各的：同一个状态在这里能做的，在那里也要能做。 -->
              <n-button
                v-for="a in actionsFor(row).primary"
                :key="a.key"
                size="small"
                :type="a.tone === 'primary' ? 'primary' : 'default'"
                :loading="pendingIds.includes(row.id)"
                :disabled="pendingIds.includes(row.id)"
                @click="applyCommand(row.id, row.status, a.target)"
              >
                {{ a.label }}
              </n-button>
              <!-- 「改状态…」：列出全部合法转移。看板有、表格没有的话，
                   用户在表格里学不到「还能去哪」。终态不显示死按钮，
                   改说事实（与弹窗同一句文案）。 -->
              <n-dropdown
                v-if="actionsFor(row).all.length"
                :options="statusOptions(row)"
                trigger="click"
                @select="(target) => applyCommand(row.id, row.status, target)"
              >
                <n-button size="small" quaternary :disabled="pendingIds.includes(row.id)">
                  改状态…
                </n-button>
              </n-dropdown>
              <span v-else class="action-terminal">{{ actionsFor(row).terminal }}</span>
              <UndoButton :item="row" :disabled="pendingIds.includes(row.id)" @undo="openUndo(row)" />
            </div>
          </template>
        </vxe-column>
      </vxe-table>
    </div>

    <template v-else>
      <!-- 状态图例：画布 column-header 件里的 .states 形态（色点 + 状态名）。
           画布规则是「颜色只由点承载」（the six state colours, carried only by dots），
           那点就必须有名字可查，否则色觉障碍用户无法区分「待处理」和「已关闭」。
           列头标题本来就是状态名，不需要再给每个点加标签；图例是唯一的对照表。

           形状与列头**一致**：列头顶部是虚线圈（.col-state），图例也用它。
           之前图例是 12px 实心圆、列头是 13px 虚线圈 —— 用户读图例学到的是
           「实心圆 = 状态」，到列头看到虚线圈会以为是另一类标记，
           那四个虚线圈就成了无图例可查的图形。 -->
      <div class="state-legend">
        <span class="legend-label">状态色</span>
        <span v-for="col in columns" :key="col.key" class="legend-item">
          <span class="col-state" :class="`pm-state--${col.key}`" aria-hidden="true"><i /></span>
          {{ col.title }}
        </span>
      </div>

      <!-- 泳道：按负责人 / 严重度 / 来源 / 优先级把看板切成若干横排。
           泳道只是「分组看」，跨泳道不能拖 —— 跨泳道意味着改属性，
           而改属性没有对应的命令（状态机只认状态流转）。 -->
      <div class="lane-bar">
        <span class="note" style="margin: 0">泳道</span>
        <n-select
          aria-label="按泳道分组"
          :value="laneField"
          :options="laneOptions"
          style="width: 150px"
          @update:value="(v) => (laneField = v)"
        />
        <span v-if="laneField" class="note" style="margin: 0">
          泳道内拖拽改状态；跨泳道不可拖
        </span>
      </div>

      <div v-if="!sections.length" class="note">{{ emptyText }}</div>

      <section
        v-for="sec in sections"
        :key="sec.key || '__all__'"
        class="lane"
        :data-lane="sec.key || undefined"
      >
        <h4 v-if="sec.title" class="lane-title">
          {{ sec.title }}
          <span class="count">{{ sec.total }}</span>
        </h4>
        <div class="board">
          <div
            v-for="col in columns"
            :key="col.key"
            class="col"
            :data-col="col.key"
            :aria-label="sec.title ? `${sec.title} / ${col.key}列` : `${col.key}列`"
          >
            <h3>
              <span class="col-state" :class="`pm-state--${col.key}`" aria-hidden="true">
                <i />
              </span>
              {{ col.title }}
              <span class="count">{{ sec.boards[col.key].length }}</span>
            </h3>
            <VueDraggable
              v-model="sec.boards[col.key]"
              class="list"
              :group="sec.group"
              :animation="sortableAnimation"
              :delay="180"
              :delay-on-touch-only="true"
              :touch-start-threshold="5"
              :fallback-tolerance="6"
              ghost-class="card-ghost"
              chosen-class="card-chosen"
              @start="onDragStart"
              @end="onDragEnd"
            >
              <WorkItemCard
                v-for="item in sec.boards[col.key]"
                :key="item.id"
                :item="item"
                :pending="pendingIds.includes(item.id)"
                :error="cardErrors[item.id]"
                @open="onCardOpen"
              >
                <!-- 键盘替代路径：拖拽不是唯一入口（WCAG 2.5.7） -->
                <template #actions>
                  <!-- 终态不显示 disabled 的「改状态…」：死按钮让人以为功能坏了。
                       说一句事实（与表格、弹窗同一句文案）。 -->
                  <n-dropdown
                    v-if="actionsFor(item).all.length"
                    :options="statusOptions(item)"
                    trigger="click"
                    @select="(target) => move(item, target)"
                  >
                    <n-button size="small" quaternary :disabled="pendingIds.includes(item.id)">
                      改状态…
                    </n-button>
                  </n-dropdown>
                  <span v-else class="note action-terminal">{{ actionsFor(item).terminal }}</span>
                  <UndoButton
                    :item="item"
                    quaternary
                    :disabled="pendingIds.includes(item.id)"
                    @undo="openUndo(item)"
                  />
                  <span v-if="pendingIds.includes(item.id)" class="note" style="margin: 0">
                    提交中…
                  </span>
                </template>
              </WorkItemCard>
            </VueDraggable>
          </div>
        </div>
      </section>
    </template>

    <!-- 工单详情弹窗：点表格行或看板卡片打开 -->
    <FollowUpModal
      v-model:show="detailModal"
      :item="currentItem"
      :project-name="projectName(currentItem?.project_id)"
      @changed="reload"
    />

    <UndoFollowUpModal v-model:show="undoModal" :target="undoTarget" @undone="reload" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { VueDraggable } from 'vue-draggable-plus'
import api from '../api/index.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { useFlipMove } from '../composables/useFlipMove.js'
import { prefersReducedMotion } from '../composables/useReducedMotion.js'
import { errorText, notify } from '../feedback.js'
import FollowUpModal from '../components/FollowUpModal.vue'
import UndoButton from '../components/UndoButton.vue'
import UndoFollowUpModal from '../components/UndoFollowUpModal.vue'
import WorkItemCard from '../components/WorkItemCard.vue'
import { useUndoFollowUp } from '../composables/useUndoFollowUp.js'
import { actionsFor, nextTransitions, runTransition } from '../followUpState.js'

const route = useRoute()
const router = useRouter()

/**
 * 视图选择写 URL：刷新 / 后退保持同一个视图。
 * 默认是看板 —— 看板是这个页面的主视图（拖拽改状态是主要动作），
 * 表格是「看明细 / 对账」的辅助视图。
 * URL 上没带 view 参数时就是看板；带了 table 才是表格。
 */
const view = computed({
  get: () => (route.query.view === 'table' ? 'table' : 'board'),
  set: (v) => router.replace({ query: { ...route.query, view: v } }),
})

const columns = [
  { key: '待处理', title: '待处理' },
  { key: '处理中', title: '处理中' },
  { key: '待确认', title: '待确认' },
  { key: '已关闭', title: '已关闭' },
]

const board = reactive({ 待处理: [], 处理中: [], 待确认: [], 已关闭: [] })

/**
 * 卡片跨列移动的空间连续性（FLIP）。
 *
 * 落位与回滚都走它：先量旧位置，DOM 更新后再量新位置，
 * 中间补一段过渡。否则卡片是「瞬间跳」过去的 ——
 * 实测松手那一帧 x 从 366 跳到 532、y 从 190 跳到 356，没有过渡帧。
 */
const flip = useFlipMove({})

/**
 * SortableJS 的让位补间时长。
 *
 * 「减少动态效果」时置 0：SortableJS 的 animation 是它自己逐帧改 transform
 * 的 JS 补间，CSS 的 @media (prefers-reduced-motion: reduce) 压不住它
 * （那条只管 animation-duration / transition-duration）。
 * 置 0 之后拖拽时其它卡片直接让位，不做滑行。
 *
 * FLIP 自己那侧在 useFlipMove 里已经判了，这里补的是 SortableJS 这侧。
 */
const sortableAnimation = computed(() => (prefersReducedMotion() ? 0 : 150))

const { data, loading, error, stale, run } = useAsyncList((signal) =>
  api.followUps({}, { signal })
)
const rows = computed(() => data.value || [])
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: followUpsTableView } = useTableScroll(rows, 'follow-ups-table')

/**
 * 泳道（自定义分组）：看板按指定维度切成若干横排。
 *
 * 列永远是状态（状态机不认别的列），泳道只是「在一屏里按某维度分区看」。
 * 写进 URL（?lane=assignee|severity|source|priority）—— 刷新/后退保持同一视图。
 * 跨泳道不能拖：跨泳道等于改属性，而改属性没有对应命令。
 */
const LANE_FIELDS = [
  { key: '', label: '不分组' },
  { key: 'assignee', label: '按负责人' },
  { key: 'severity', label: '按严重度' },
  { key: 'source', label: '按来源' },
  { key: 'priority', label: '按优先级' },
]
const laneOptions = LANE_FIELDS.map((f) => ({ label: f.label, value: f.key }))
const laneField = computed({
  get: () => {
    const v = route.query.lane
    return LANE_FIELDS.some((f) => f.key === v) ? v : ''
  },
  set: (v) => router.replace({ query: { ...route.query, lane: v || undefined } }),
})

const SEV_ORDER = ['P0', 'P1', 'P2', 'P3']
const SRC_ORDER = ['验收打回', '日常', '线上', '客户']

/** 一个工单在某泳道维度下的分组键（空值归到 __none__） */
function laneKeyOf(item, field) {
  if (!item) return '__none__'
  if (field === 'assignee') return item.assignee_id || '__none__'
  return item[field] || '__none__'
}
function laneTitleOf(key, field, sample) {
  if (key === '__none__') return field === 'assignee' ? '未指派' : '未填'
  if (field === 'assignee') return sample?.assignee_name || key
  return key
}

/** 当前泳道维度下有哪些泳道（按固定顺序排） */
const lanes = computed(() => {
  const field = laneField.value
  if (!field) return []
  const seen = new Map()
  for (const r of rows.value) {
    const k = laneKeyOf(r, field)
    if (!seen.has(k)) seen.set(k, laneTitleOf(k, field, r))
  }
  const entries = [...seen.entries()]
  const orderOf = (k) => {
    if (field === 'severity' || field === 'priority') {
      const i = SEV_ORDER.indexOf(k)
      return i === -1 ? 100 : i
    }
    if (field === 'source') {
      const i = SRC_ORDER.indexOf(k)
      return i === -1 ? 100 : i
    }
    return 0
  }
  entries.sort((a, b) => {
    if (a[0] === '__none__' && b[0] !== '__none__') return 1
    if (b[0] === '__none__' && a[0] !== '__none__') return -1
    if (field === 'assignee') return a[1].localeCompare(b[1], 'zh')
    return orderOf(a[0]) - orderOf(b[0])
  })
  return entries.map(([key, title]) => ({ key, title }))
})

/** 泳道模式下的看板：泳道 key → { 状态: 卡片[] }（v-model 要写回数组） */
const laneBoards = reactive({})

function rebuildLaneBoards() {
  const field = laneField.value
  for (const k of Object.keys(laneBoards)) delete laneBoards[k]
  if (!field) return
  const empty = () => ({ 待处理: [], 处理中: [], 待确认: [], 已关闭: [] })
  for (const l of lanes.value) laneBoards[l.key] = empty()
  for (const col of columns) {
    for (const item of board[col.key]) {
      const k = laneKeyOf(item, field)
      if (!laneBoards[k]) laneBoards[k] = empty()
      laneBoards[k][col.key].push(item)
    }
  }
}

/** 渲染用：无泳道时就是一个整体 section（boards = board），有泳道时每条泳道一个 section */
const sections = computed(() => {
  if (!laneField.value) {
    return [{ key: '', title: '', boards: board, total: rows.value.length, group: 'followup' }]
  }
  return lanes.value.map((l) => {
    const b = laneBoards[l.key] || { 待处理: [], 处理中: [], 待确认: [], 已关闭: [] }
    const total = columns.reduce((n, c) => n + (b[c.key]?.length || 0), 0)
    return {
      key: l.key,
      title: l.title,
      boards: b,
      total,
      // 泳道内共用一组名，跨泳道不同组 → SortableJS 不允许跨泳道落卡
      group: `followup-${l.key}`,
    }
  })
})

/** 拖拽卡片所属的泳道（无泳道模式返回 null） */
function laneOfId(id) {
  if (!laneField.value) return null
  const item = (data.value || []).find((r) => r.id === id)
  return item ? laneKeyOf(item, laneField.value) : null
}

/**
 * 正在提交的工单 id 集合（卡片上加 pending 态，按钮禁用）。
 *
 * 原来这里是两个状态：busyId（单值，给按钮 loading/disabled）
 * 与 pendingIds（数组，给卡片 pending 态）。双轨会出事：
 * 并发提交两张卡时，B 的 finally 把 busyId 清空，A 的按钮就提前解禁了，
 * 用户能在 A 还没落库时再点一次。
 * 现在只有一个集合，两个用途都从它取。
 */
const pendingIds = ref([])
/**
 * 命令失败时，错误落在**哪张卡**上：id -> 错误文案。
 *
 * 为什么要就地提示：naive-ui 的 message 挂在屏幕顶部居中，
 * 实测离出错的卡片 356px —— 卡片在看板第四列而用户在看第一列时，
 * 提示完全在视野外，用户只看到卡片跳回去却不知道为什么。
 * 就地提示让「哪张卡出错了、为什么」和卡在一起。
 *
 * toast 仍然留着：屏幕顶部那条是全局信号，屏幕滚动后仍可见。
 */
const cardErrors = ref({})
/** 工单详情弹窗 */
const detailModal = ref(false)
const currentItem = ref(null)
/** 撤销弹窗（看板移动要可逆） */
const { undoModal, undoTarget, openUndo } = useUndoFollowUp(() => run())
/** 项目名缓存：弹窗里要显示项目名，列表接口只给 project_id */
const projectNames = ref({})
/** 拖拽中标记：Esc 取消时置 dragCancelled，松手时据此回滚 */
const dragging = ref(false)
let dragCancelled = false

/**
 * Esc 取消：靠 dragend 的 dropEffect 判定，不是靠 keydown。
 *
 * 为什么不用 keydown：原生 HTML5 拖拽进行时，浏览器**不派发 keydown** ——
 * 实测拖拽中按 Esc，window/document 上的 keydown 监听器一个都不触发，
 * 所以原来那个 onKeydown 永远等不到「已取消」，拖拽照常落库。
 *
 * 浏览器自己的取消信号在 dragend 上：按 Esc 取消时 dragend 立刻触发，
 * 且 dataTransfer.dropEffect === 'none'；正常拖拽松手是 'move'。
 * 两者都实测过，可以区分开。
 */
function onDragEndNative(e) {
  const dropEffect = e?.dataTransfer?.dropEffect
  if (dropEffect === 'none') {
    dragCancelled = true
    notify.info('已取消拖拽，松手后回滚')
  }
}

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  if (error.value) return '加载失败，请点上方「重试」'
  return '还没有工单。验收判打回时会自动生成。'
})

/**
 * 状态机：现在只有一份，在 src/followUpState.js（看板、弹窗、项目详情页共用）。
 * 这里曾单独写了一份，而且把「处理中」一律映射到 verify(passed=false)，
 * 服务端只接受「待确认」来源，于是状态机第一步在界面上永远 409。
 */

/**
 * 「改状态…」下拉的选项（看板与表格共用一份）。
 *
 * 文案是「改为「X」」而不是动作动词：下拉里的每一项都是一个**状态**，
 * 和直出按钮的「开始处理」「提交复验」是两套语义（一个是目标，一个是动作）。
 * 两者都指向同一条转移表（actionsFor），所以不会给出非法目标。
 */
function statusOptions(item) {
  return actionsFor(item).all.map((t) => ({
    label: `改为「${t.target}」`,
    key: t.target,
  }))
}

function setView(v) {
  view.value = v
}

function reload() {
  run()
}

/** 打开工单详情弹窗 */
function openDetail(item) {
  if (!item) return
  currentItem.value = item
  detailModal.value = true
  loadProjectName(item.project_id)
}

/**
 * 点卡片打开详情。
 * 两种情况不打开：刚拖完（拖拽自带 click）、正在提交。
 * 「点在操作按钮上」由卡片组件自己挡（它把动作区排除在点击之外）。
 */
function onCardOpen(item) {
  if (dragging.value) return
  if (pendingIds.value.includes(item.id)) return
  openDetail(item)
}

/** 表格行点击（操作列除外） */
function onCellClick({ row, column }) {
  if (column?.title === '操作') return
  openDetail(row)
}

/** 弹窗里要显示项目名：列表接口只给 project_id，这里按需拉一次 */
async function loadProjectName(projectId) {
  if (!projectId || projectNames.value[projectId]) return
  try {
    const list = await api.projects()
    const map = {}
    for (const p of list || []) map[p.id] = p.name
    projectNames.value = map
  } catch {
    /* 拿不到项目名不影响看工单，弹窗里退回显示 project_id */
  }
}

function projectName(projectId) {
  return projectId ? projectNames.value[projectId] || '' : ''
}

function syncBoard() {
  const list = data.value || []
  for (const c of columns) {
    board[c.key] = list.filter((r) => r.status === c.key).map((r) => ({ ...r }))
  }
  rebuildLaneBoards()
}

async function applyCommand(id, from, to) {
  if (pendingIds.value.includes(id)) return
  pendingIds.value = [...pendingIds.value, id]
  // 乐观：先在本地挪卡片（空间连续性，卡片立刻在新列，不用等网络）
  //
  // 为什么不能按列反查：vue-draggable-plus 在 @end 之前就先发了
  // update:modelValue —— 它把 DOM 顺序写回数组，源列里已经没有这张卡了。
  // 实测 @end 时 board['待处理'] 只剩 14 条，find() 返回 undefined，
  // 整个乐观块被跳过：卡片同时留在两列，列计数也错（15/16 而不是 14/15）。
  //
  // 改成按 id 在所有列里找：不管它此刻在哪列，都能把它摘出来。
  //
  // 挪之前量一次位置（FLIP 的 First）。
  // 拖拽路径已经在 onDragStart 量过了（那时节点还在原列）；
  // 按钮/下拉路径是在这里才发生移动，所以在这里量。
  if (!flip.hasCaptured()) flip.capture()
  const srcCol = columns.find((c) => board[c.key].some((r) => r.id === id))
  const item = srcCol ? board[srcCol.key].find((r) => r.id === id) : null
  if (item) {
    board[srcCol.key] = board[srcCol.key].filter((r) => r.id !== id)
    board[to] = [...board[to], { ...item, status: to }]
    rebuildLaneBoards()
  }
  await nextTick()
  flip.play()
  try {
    // 走共享状态机（与表格、项目详情页、弹窗同一份转移表）
    await runTransition(from, to, api, id)
    // 这次成功了，卡上之前挂的错误就过时了，清掉
    if (cardErrors.value[id]) {
      const next = { ...cardErrors.value }
      delete next[id]
      cardErrors.value = next
    }
    await run()
  } catch (e) {
    // 回滚：服务端拒绝（非法转移 / 越权）时以服务端数据为准重排卡片
    //
    // 回滚也走一遍 FLIP：卡片从「乐观放的位置」滑回「服务端说的位置」，
    // 用户能看到它「被退回」，而不是凭空跳回去。
    flip.capture()
    syncBoard()
    await nextTick()
    flip.play()
    // 错误提示落在出错的那张卡上（就地），不只是屏幕顶上的 toast
    cardErrors.value = { ...cardErrors.value, [id]: errorText(e) }
    notify.error(e)
  } finally {
    pendingIds.value = pendingIds.value.filter((x) => x !== id)
  }
}

function move(item, target) {
  if (!item) return
  const from = item.status
  if (from === target) return
  // 非法转移不发给服务端：直接提示并按服务端数据重排
  if (!nextTransitions(from).some((t) => t.target === target)) {
    notify.warning(`状态机不支持把「${from}」改成「${target}」`)
    reload()
    return
  }
  applyCommand(item.id, from, target)
}

/**
 * 拖拽落点按「指针在哪一列」判定，不看 SortableJS 的 e.to。
 * 原因（详见 docs/13 §4.8）：列表元素只有卡片高，视觉上是整列；
 * 指针坐标的命中区与用户看到的一致，空列也能落。
 */
function columnAtPoint(x, y, lane) {
  const cols = document.querySelectorAll('[data-col]')
  for (const el of cols) {
    if (lane) {
      // 泳道模式：只看同一条泳道里的列（跨泳道不可拖）。
      const holder = el.closest('[data-lane]')
      if (!holder || holder.dataset.lane !== lane) continue
    }
    const r = el.getBoundingClientRect()
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) {
      return el.dataset.col
    }
  }
  return null
}

function onDragStart(e) {
  dragging.value = true
  dragCancelled = false
  // FLIP 的 First 必须在**拖起时**量：松手后 SortableJS 已经把节点
  // 搬到目标列了，那时再量量到的已经是新位置，没有「旧位置」可补间。
  flip.capture()
}

async function onDragEnd(e) {
  dragging.value = false
  const fid = e.item?.dataset?.fid
  const from = e.item?.dataset?.status
  if (dragCancelled) {
    // Esc 取消：把 SortableJS 搬动过的节点清掉，再按服务端数据重排。
    //
    // 为什么必须清：SortableJS 直接搬 DOM 节点，Vue 的 vdom 并不知道 ——
    // 它仍以为那张卡在原列。取消后 SortableJS 把节点放回原列末尾，
    // Vue 随后按新数据重渲染又画了一份，于是同一张卡在原列出现两份
    // （实测 DOM 里同一 fid 两个节点）。
    //
    // 做法：把该 fid 的所有节点从 DOM 摘掉，Vue 的 vdom 里也就只剩下
    // 「这个位置该有一张卡」；run() 重新取数后 Vue 会重建它们，
    // 节点归位交给 vdom，不再手工 appendChild（手工搬会跟 vdom 打架）。
    if (fid) {
      dropStaleNodes(fid)
    }
    dragCancelled = false
    await run()
    return
  }
  if (!fid) {
    await run()
    return
  }
  const ev = e.originalEvent
  const lane = laneOfId(fid)
  const byPointer =
    ev && typeof ev.clientX === 'number'
      ? columnAtPoint(ev.clientX, ev.clientY, lane)
      : null
  // 泳道模式不允许走 e.to 兜底：它可能是另一条泳道的列（跨泳道不可拖）
  const to = byPointer || (lane ? null : e.to?.closest?.('[data-col]')?.dataset?.col)
  // 同列内排序 / 松手仍在原列：不动库，只刷视图（列表顺序以服务端排序为准）
  if (!to || to === from) {
    await run()
    return
  }
  // 非法转移不发给服务端：提示并按服务端数据重排
  if (!nextTransitions(from).some((t) => t.target === to)) {
    notify.warning(`状态机不支持把「${from}」拖到「${to}」，已回滚`)
    await run()
    return
  }
  // 搬成功了也要清 SortableJS 搬过去的那个旧节点。
  //
  // SortableJS 直接搬 DOM 节点，Vue 的 vdom 不知道它被搬了。
  // 乐观更新把 board 里那张卡挪到新列后，Vue 会在新列画一张新的，
  // 而 SortableJS 搬过去的旧节点还留在原列 —— 同一张卡出现两份，
  // 列计数也多一个（实测 DOM 里 61 张卡，数据层是 60）。
  //
  // 清掉旧节点后，位置交给 Vue 的 vdom：它按 board 画，
  // 原列少一张（数据层已经是 14），新列多一张（16）。
  dropStaleNodes(fid)
  await applyCommand(fid, from, to)
}

/**
 * 把 SortableJS 搬动过的旧节点从 DOM 摘掉。
 *
 * SortableJS 直接搬 DOM 节点，Vue 的 vdom 并不知道这回事：
 * 它仍按 board 画卡片，于是被搬走的那张卡会留下一个「幽灵节点」，
 * 同一张卡在 DOM 里出现两次。
 *
 * 摘掉之后 Vue 按 board 重画，位置由数据说了算，不再有幽灵。
 * 只摘被搬的那张卡（按 fid 定位），别的卡不动。
 */
function dropStaleNodes(fid) {
  if (!fid) return
  document.querySelectorAll(`.card[data-fid="${fid}"]`).forEach((n) => n.remove())
}

/**
 * 挂 dragend 监听（捕获阶段）：SortableJS 自己也在 dragend 上处理 drop，
 * 捕获阶段先跑，能在它 apply 之前把「这次是取消」标记好。
 *
 * 用 capture 是必须的：dragend 冒泡时 SortableJS 已经处理完了，
 * 那时再标记就晚了。
 */
function onMountedDragend() {
  document.addEventListener('dragend', onDragEndNative, true)
}

watch(data, syncBoard)
watch(laneField, rebuildLaneBoards)
watch(error, (e) => {
  if (e) notify.error(e)
})

onMounted(() => {
  run()
  onMountedDragend()
})
onUnmounted(() => {
  document.removeEventListener('dragend', onDragEndNative, true)
})
</script>

<style scoped>
/* 看板样式取自 taste/plane 画布的 layout / column-header 两个 piece：
   列是「井」（f3f3f4），列头是状态点 + 名字 + 计数，卡片是白底 8px 圆角。
   画布规则：状态色只由小圆点承载，不铺面。 */
/* 状态图例：画布 column-header 件的 .states 形态。
   形状与列头一致：用 .col-state 的 13px 虚线圈（不是实心 .pm-dot），
   颜色走 .pm-state--*（与列头同一组 token），不写新字面量。
   文字 450 12px/14px ink-faint，项间距 14px，图标与文字间距 7px。 */
.state-legend {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-14);
  margin-bottom: var(--pm-gap-12);
}
.legend-label {
  font-size: var(--pm-text-caption);
  font-weight: 450;
  line-height: 14px;
  color: var(--pm-ink-ghost);
}
.legend-item {
  display: flex;
  align-items: center;
  /* 点与文字 7px：画布 .states div 的原值，不在间距刻度上 */
  gap: 7px;
  font-size: var(--pm-text-caption);
  font-weight: 450;
  line-height: 14px;
  color: var(--pm-ink-faint);
}
.board {
  display: flex;
  gap: var(--pm-gap-24);
  align-items: stretch;
}
/* 泳道：横向一条一条的 board，标题 + 计数 */
.lane-bar {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-12);
}
.lane {
  margin-bottom: var(--pm-gap-20);
}
.lane-title {
  margin: 0 0 var(--pm-gap-8);
  font-size: var(--pm-text-body);
  font-weight: 500;
  color: var(--pm-ink);
  display: flex;
  align-items: center;
}
.col {
  flex: 1;
  min-width: 0;
  background: var(--pm-canvas);
  border-radius: var(--pm-radius-lg);
  padding: var(--pm-gap-12);
  min-height: 320px;
}
.col h3 {
  font-size: var(--pm-text-body);
  font-weight: 500;
  line-height: 20px;
  margin: 0;
  padding: var(--pm-gap-6) 0;
  display: flex;
  align-items: center;
  gap: var(--pm-gap-4);
  color: var(--pm-ink);
}
/* 列头状态点：画布里是一个虚线圈，列头用实心点（更小，够用） */
.col-state {
  width: 20px;
  height: 20px;
  display: grid;
  place-items: center;
  flex: none;
}
.col-state i {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 1.5px dashed currentColor;
  display: block;
}
.count {
  font-weight: 500;
  color: var(--pm-ink-ghost);
  padding-left: 8px;
  font-variant-numeric: tabular-nums;
}
/* 列表撑满整列：可拖放面积 = 用户看到的那一列（否则空列只有 0 高度，拖上去没反应） */
.list {
  min-height: 260px;
  height: calc(100% - 32px);
  display: grid;
  gap: var(--pm-gap-8);
  align-content: start;
}
/* vuedraggable 的拖拽幽灵态：半透明，占位不变 */
.card-ghost {
  opacity: 0.45;
}
</style>
