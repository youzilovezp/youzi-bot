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
          <span class="bl-col-count tabular-nums" :title="`${col}：${board[col].length} 张卡片`">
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
            <LucideMaximize2 v-if="onlyCol !== col" :size="14" aria-hidden="true" />
            <LucideMinimize2 v-else :size="14" aria-hidden="true" />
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
            <LucidePlus :size="14" aria-hidden="true" />
            添加卡片
          </button>
        </footer>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { VueDraggable } from 'vue-draggable-plus'
import { LucideMaximize2, LucideMinimize2, LucidePlus } from '@lucide/vue'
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

/** 「只看这一列」：列头的聚焦按钮 */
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
 * 动效上补一段 FLIP：`epoch ++` 让整列换 key 重挂载，SortableJS 自己的 150ms 补间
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

<style scoped>
.bl-board-wrap {
  min-width: 0;
}

/* 桌面优先：4 列等宽铺满可视区，不出现「第 4 列被切一半 + 横向大滚动条」。
 * 宽度实在放不下（<1180px 含侧栏）时退回横向滚动的 flex。 */
.bl-board {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-items: start;
  gap: 0.75rem;
  padding-bottom: 0.75rem;
}
@media (max-width: 1180px) {
  .bl-board {
    display: flex;
    overflow-x: auto;
  }
}
/* 只看一列：这一列铺满整行（否则单列只占 1/4 宽、右边全空，像页面坏了） */
.bl-board--single {
  grid-template-columns: minmax(0, 1fr);
}
@media (max-width: 1180px) {
  .bl-board--single .bl-col {
    flex: 1 1 auto;
  }
}

/* 列：panel 表面（比页面地亮一档），卡片再亮一档 —— 靠底色深浅分层，不靠内阴影。
 * 数据表面不透明（Glass Boundary Rule）：背后是几百行卡片，玻璃会持续重绘。 */
.bl-col {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 0;
  width: 100%;
  padding: 0.625rem;
  background: var(--yz-panel);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-panel);
}
@media (max-width: 1180px) {
  .bl-col {
    flex: 0 0 16.5rem;
  }
}

.bl-col-head {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  min-height: 1.75rem;
  padding: 0 0.25rem;
}

/* 列名压一点品牌色：看板是产品的门面，「流程的每一步」应该有节奏感，
 * 现在全是墨色标题，四列看上去是一段平铺的列表。 */
.bl-col-name {
  margin: 0;
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
  font-weight: 700;
  letter-spacing: -0.01em;
}

/* 序号徽章：列的「第几步」，与表格分组头的序号同一套样式 */
.bl-col-no {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  min-width: 1.125rem;
  height: 1.125rem;
  padding: 0 0.25rem;
  border: 1px solid var(--yz-line);
  border-radius: 0.25rem;
  background: var(--yz-card);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-micro);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

/* 序号徽章染上该列的状态色：列头一排「1 2 3 4」本来只是序号，
 * 上了状态色就变成了一条状态光谱 —— 扫一眼列头就知道这一列是什么状态，
 * 和卡片左缘那道脊线是同一套语义。
 * 状态色只用在徽章（面积小、有边框），不用在列名文字上：
 * idle（#8b95a3）压白底只有 3.2:1，当标题文字不达 4.5:1。 */
.bl-col[data-col='待处理'] .bl-col-no {
  border-color: var(--yz-state-idle);
  color: var(--yz-ink-soft);
  background: color-mix(in srgb, var(--yz-state-idle) 14%, var(--yz-card));
}
.bl-col[data-col='处理中'] .bl-col-no {
  border-color: var(--yz-state-active);
  color: var(--yz-state-active);
  background: color-mix(in srgb, var(--yz-state-active) 14%, var(--yz-card));
}
.bl-col[data-col='待确认'] .bl-col-no {
  border-color: var(--yz-state-pending);
  color: var(--yz-state-pending);
  background: color-mix(in srgb, var(--yz-state-pending) 16%, var(--yz-card));
}
.bl-col[data-col='已关闭'] .bl-col-no {
  border-color: var(--yz-state-done);
  color: var(--yz-state-done);
  background: color-mix(in srgb, var(--yz-state-done) 14%, var(--yz-card));
}

.bl-col-count {
  padding: 0 0.375rem;
  border: 1px solid var(--yz-line-subtle);
  border-radius: var(--yz-radius-pill);
  background: var(--yz-card);
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  line-height: 1.375rem;
}

.bl-col-more {
  display: inline-grid;
  place-items: center;
  margin-left: auto;
  width: 1.75rem;
  height: 1.75rem;
  border: 0;
  border-radius: var(--yz-radius-control);
  background: transparent;
  color: var(--yz-ink-ghost);
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.bl-col-more:hover {
  background: var(--yz-card);
  color: var(--yz-ink);
}
.bl-col-more[aria-pressed='true'] {
  background: var(--yz-selection-bg);
  color: var(--yz-selection-text);
}

.bl-cards {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-height: 2.5rem;
  border-radius: var(--yz-radius-control);
}
.bl-cards--empty::after {
  content: '把卡片拖到这里，或点下方「添加卡片」';
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 3.5rem;
  padding: 0.5rem;
  border: 1px dashed var(--yz-line-strong);
  border-radius: var(--yz-radius-control);
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  text-align: center;
}

.bl-col-foot {
  padding-top: 0.25rem;
}

.bl-add {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  width: 100%;
  padding: 0.375rem 0.5rem;
  border: 0;
  border-radius: var(--yz-radius-control);
  background: transparent;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-sm);
  text-align: left;
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.bl-add:hover {
  background: var(--yz-card);
  color: var(--yz-ink);
}

.bl-tools {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}
.bl-tools-spacer {
  flex: 1;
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
</style>
