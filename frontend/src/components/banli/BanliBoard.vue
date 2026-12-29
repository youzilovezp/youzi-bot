<template>
  <div ref="boardWrap" class="bl-board-wrap">
    <div v-if="onlyCol" class="bl-tools">
      <span class="bl-tools-spacer"></span>
      <button
        type="button"
        class="bl-tool-btn bl-tool-btn--on"
        @click="onlyCol = null"
      >
        只看「{{ onlyCol }}」· 显示全部列
      </button>
    </div>

    <div class="bl-board" :class="{ 'bl-board--single': Boolean(onlyCol) }" role="group" aria-label="看板列">
      <section v-for="col in shownColumns" :key="col" class="bl-col" :data-col="col">
        <header class="bl-col-head">
          <span class="bl-col-no" aria-hidden="true">{{ STATUSES.indexOf(col) + 1 }}</span>
          <h3 class="bl-col-name">{{ col }}</h3>
          <span class="bl-col-count" :title="`${col}：${board[col].length} 张卡片`">
            {{ board[col].length }}
          </span>
          <button
            type="button"
            class="bl-col-more"
            :aria-pressed="onlyCol === col"
            :title="onlyCol === col ? '显示全部列' : `只看「${col}」这一列（再点一次恢复全部列）`"
            :aria-label="onlyCol === col ? '显示全部列' : `只看「${col}」这一列`"
            @click="onlyCol = onlyCol === col ? null : col"
          >
            ⋯
          </button>
        </header>

        <!-- 拖拽为主路径；卡片动作区是键盘可达的替代路径 -->
        <VueDraggable
          :key="`drg-${col}-${epoch}`"
          v-model="board[col]"
          class="bl-cards"
          :class="{ 'bl-cards--empty': !board[col].length }"
          group="banli-board"
          :animation="150"
          :delay="120"
          :delay-on-touch-only="true"
          :touch-start-threshold="5"
          :fallback-tolerance="6"
          ghost-class="bl-card--ghost"
          chosen-class="bl-card--chosen"
          aria-label="卡片列表，可拖拽或点卡片标题打开"
          @end="onDragEnd"
        >
          <BanliCard
            v-for="item in board[col]"
            :key="`${epoch}:${item.id}`"
            :item="item"
            :pending="pendingIds.includes(item.id)"
            :error="errors[item.id]"
            :show-project="showProject"
            @open="emit('open', $event)"
            @advance="(it, target) => emit('advance', it, target)"
            @reject="(it) => emit('reject', it)"
            @undo="emit('undo', $event)"
            @defects="emit('defects', $event)"
          />
        </VueDraggable>

        <!-- 终态列（已关闭）不给「添加卡片」：新工单不能凭空落到终态，
             否则会自动补走一条验收链路（处理中→待确认→已关闭），把
             「测试了几次 / 修复时长 / 返工周期」这些口径弄脏。 -->
        <footer v-if="!isTerminal(col)" class="bl-col-foot">
          <button type="button" class="bl-add" :aria-label="`在「${col}」新增卡片`" @click="emit('add', col)">
            ＋ 添加卡片
          </button>
        </footer>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { VueDraggable } from 'vue-draggable-plus'
import { notify } from '../../feedback.js'
import { FOLLOW_UP_STATUSES, canTransition, nextTransitions } from '../../followUpState.js'
import { enterList, flipFrom } from '../../motion.js'
import BanliCard from './BanliCard.vue'

const props = defineProps({
  /** 当前看板范围内的工单（/api/follow-ups） */
  rows: { type: Array, default: () => [] },
  /** 命令在途的工单 id */
  pendingIds: { type: Array, default: () => [] },
  /** 工单 id → 内联错误文案 */
  errors: { type: Object, default: () => ({}) },
  /** 跨项目看板：卡片上要露出所属项目 */
  showProject: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'add', 'advance', 'reject', 'undo', 'defects'])

const STATUSES = FOLLOW_UP_STATUSES

/** 终态列（没有下一跳）：列底不提供「添加卡片」 */
function isTerminal(status) {
  return nextTransitions(status).length === 0
}

/** 「只看这一列」：列头 ⋯ 打开的聚焦态 */
const onlyCol = ref(null)
/** 列表重建版本：拖拽后 SortableJS 搬过真实 DOM 节点，vdom 不知情，
 *  换 key 让 Vue 整列重画，避免同一张卡在两列各出现一份 */
const epoch = ref(0)

const board = reactive(Object.fromEntries(STATUSES.map((s) => [s, []])))

/**
 * 拖拽的乐观落位：{ fid, to, index }[]。
 *
 * 为什么要它：拖完 `syncBoard()` 按**服务端数据**重排，而命令还在途，
 * 服务端数据里这张卡还在原列 —— 卡片会先弹回原列，等 reload() 回来再跳到目标列。
 * 用户看到的是「放下 → 弹回 → 再跳过去」两次跳变，比不动更糟。
 *
 * 做法：合法转移时先把这张卡**留在用户放下的位置**，等命令结束再按服务端数据核对。
 * 判据用 pendingIds（父组件在 finally 里摘掉它，成功与失败都会）：
 * 摘掉时服务端数据已经落地（成功路径先 await reload() 再 finally），
 * 落点对得上就是确认，对不上就是被拒 —— 两种情况都不需要额外的超时兜底。
 */
const optimistic = ref([])

// 筛选（关键词 / 负责人 / 严重度 / 来源）在看板页的统一筛选条里做完了，
// 这里只管把传进来的 rows 分到各列。
function syncBoard() {
  for (const s of STATUSES) board[s] = props.rows.filter((r) => r.status === s)
  for (const o of optimistic.value) {
    // 服务端已经把它放到目标列：按服务端数据画，乐观项自然失效
    if (board[o.to].some((r) => r.id === o.fid)) continue
    const at = board[o.from].findIndex((r) => r.id === o.fid)
    if (at < 0) continue // 卡片被筛掉或删了：服务端数据里已经没有它
    const [item] = board[o.from].splice(at, 1)
    board[o.to].splice(Math.min(o.index, board[o.to].length), 0, item)
  }
}

watch(() => props.rows, syncBoard, { immediate: true })

/** 命令结束（成功或失败）后清掉对应的乐观项，卡片回到服务端数据的位置 */
watch(
  () => props.pendingIds,
  (ids) => {
    if (!optimistic.value.length) return
    const still = optimistic.value.filter((o) => ids.includes(o.fid))
    if (still.length === optimistic.value.length) return
    optimistic.value = still
    syncBoard()
  },
)

/**
 * 卡片入场动效：数据第一次到齐后，卡片从下方 6px 处依次淡入。
 *
 * 只在「从空到有」时播：拖拽、筛选、翻页都会改 rows，
 * 每次都重播会让整个看板闪一下，反而看不清当前状态。
 * 用 firstLoaded 记住是不是第一次。
 *
 * 初始态不靠 CSS：motion-v 的 opacity: [0, 1] 会在播放时自己设起始值，
 * 所以不需要「先藏起来再放出来」那套。CSS 里若写 opacity: 0，
 * 脚本一旦没跑起来卡片就永远看不见 —— 不能拿可见性去换动效。
 *
 * reduced-motion 时 enterList 直接把终态写回去，不播动画
 * （见 motion.js）。
 */
const boardWrap = ref(null)
const firstLoaded = ref(false)

watch(
  () => props.rows,
  async () => {
    if (firstLoaded.value) return
    if (!props.rows.length) return
    firstLoaded.value = true
    // 等 DOM 里卡片真的渲染出来再取元素
    await nextTick()
    const cards = boardWrap.value?.querySelectorAll('.bl-card')
    if (cards?.length) enterList(cards)
  },
)

const shownColumns = computed(() =>
  onlyCol.value ? STATUSES.filter((s) => s === onlyCol.value) : STATUSES,
)

/**
 * 拖拽结束：先按服务端数据重排（清掉 SortableJS 的 DOM 残局），再决定要不要发命令。
 *
 * 动效上补一段 FLIP：`epoch++` 让整列换 key 重挂载，SortableJS 自己的 150ms 补间
 * 随旧节点一起销毁 —— 卡片和它挤开的邻居都是「瞬移」到新位置的。
 * 这里在重挂载**之前**记下所有卡片的位置，重挂载之后用 transform 从旧位置滑过去，
 * 视觉上就是一次连续的列内重排（见 motion.js 的 flipFrom）。
 */
function onDragEnd(e) {
  const fid = e.item?.dataset?.fid
  const to = e.to?.closest?.('[data-col]')?.dataset?.col
  const from = e.from?.closest?.('[data-col]')?.dataset?.col
  // 重挂载前记位置：此刻 DOM 是 SortableJS 摆好的样子，也就是用户松手时看到的画面
  const before = new Map()
  for (const node of boardWrap.value?.querySelectorAll('.bl-card[data-fid]') ?? []) {
    before.set(node.dataset.fid, node.getBoundingClientRect())
  }
  epoch.value += 1
  const item = fid ? props.rows.find((r) => r.id === fid) : null
  // 合法转移：先记下用户放下的位置，重排时用它盖过在途的服务端数据（见 optimistic）
  const legal = Boolean(item) && to && from && item.status !== to && canTransition(item.status, to)
  if (legal) {
    // 只数卡片节点：SortableJS 的 DOM 残局里可能混着 ghost / 别的占位元素
    const siblings = e.to
      ? Array.from(e.to.querySelectorAll(':scope > .bl-card[data-fid]')).map((n) => n.dataset.fid)
      : []
    optimistic.value = [
      ...optimistic.value.filter((o) => o.fid !== fid),
      { fid, from, to, index: Math.max(0, siblings.indexOf(fid)) },
    ]
  }
  syncBoard()
  if (!fid || !to) return
  if (!item || item.status === to) return
  // 拖拽落点必须是状态机能直接到达的列：不能一步到时不强拖（否则落在哪列全靠猜），
  // 明确提示该怎么走，保持与卡片动作按钮完全一致的语义。
  if (!canTransition(item.status, to)) {
    const hint = nextTransitions(item.status)[0]?.label || '打开卡片详情处理'
    notify.warning(`「${item.status}」不能直接拖到「${to}」，可先点卡片上的「${hint}」逐步推进`)
    return
  }
  emit('advance', item, to)
  // 命令先发出去（不等动画），重挂载完成后再把卡片从旧位置滑到新位置
  nextTick(() => {
    for (const node of boardWrap.value?.querySelectorAll('.bl-card[data-fid]') ?? []) {
      flipFrom(node, before.get(node.dataset.fid))
    }
  })
}
</script>
