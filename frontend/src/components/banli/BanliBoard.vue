<template>
  <div class="bl-board-wrap">
    <div class="bl-tools">
      <n-input
        v-model:value="q"
        size="small"
        clearable
        class="bl-search"
        placeholder="搜索编号 / 标题"
        aria-label="搜索卡片"
      />
      <n-select
        v-model:value="severity"
        size="small"
        clearable
        class="bl-filter"
        placeholder="严重度"
        aria-label="按严重度筛选"
        :options="SEVERITY_OPTIONS"
      />
      <span class="bl-count">共 {{ visibleRows.length }} 张卡片</span>
      <span class="bl-tools-spacer"></span>
      <button
        v-if="onlyCol"
        type="button"
        class="bl-tool-btn bl-tool-btn--on"
        @click="onlyCol = null"
      >
        只看「{{ onlyCol }}」· 显示全部列
      </button>
    </div>

    <div class="bl-board" role="group" aria-label="看板列">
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
            :aria-label="`只看「${col}」这一列`"
            @click="onlyCol = col"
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
          />
        </VueDraggable>

        <footer class="bl-col-foot">
          <button type="button" class="bl-add" :aria-label="`在「${col}」新增卡片`" @click="emit('add', col)">
            ＋ 添加卡片
          </button>
        </footer>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { VueDraggable } from 'vue-draggable-plus'
import { notify } from '../../feedback.js'
import { FOLLOW_UP_STATUSES, canTransition } from '../../followUpState.js'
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
const emit = defineEmits(['open', 'add', 'advance'])

const STATUSES = FOLLOW_UP_STATUSES
const SEVERITY_OPTIONS = ['P0', 'P1', 'P2', 'P3'].map((v) => ({ label: v, value: v }))

const q = ref('')
const severity = ref(null)
/** 「只看这一列」：列头 ⋯ 打开的聚焦态 */
const onlyCol = ref(null)
/** 列表重建版本：拖拽后 SortableJS 搬过真实 DOM 节点，vdom 不知情，
 *  换 key 让 Vue 整列重画，避免同一张卡在两列各出现一份 */
const epoch = ref(0)

const board = reactive(Object.fromEntries(STATUSES.map((s) => [s, []])))

function matches(row) {
  const kw = q.value.trim().toLowerCase()
  if (kw) {
    const hay = `${row.code || ''} ${row.title || ''}`.toLowerCase()
    if (!hay.includes(kw)) return false
  }
  if (severity.value && row.severity !== severity.value) return false
  return true
}

const visibleRows = computed(() => props.rows.filter(matches))

function syncBoard() {
  for (const s of STATUSES) board[s] = visibleRows.value.filter((r) => r.status === s)
}

watch(() => props.rows, syncBoard, { immediate: true })
watch([q, severity], syncBoard)

const shownColumns = computed(() =>
  onlyCol.value ? STATUSES.filter((s) => s === onlyCol.value) : STATUSES,
)

/** 拖拽结束：先按服务端数据重排（清掉 SortableJS 的 DOM 残局），再决定要不要发命令 */
function onDragEnd(e) {
  const fid = e.item?.dataset?.fid
  const to = e.to?.closest?.('[data-col]')?.dataset?.col
  epoch.value += 1
  syncBoard()
  if (!fid || !to) return
  const item = props.rows.find((r) => r.id === fid)
  if (!item || item.status === to) return
  if (!canTransition(item.status, to)) {
    notify.warning(`状态机不支持把「${item.status}」直接拖到「${to}」`)
    return
  }
  emit('advance', item, to)
}
</script>
