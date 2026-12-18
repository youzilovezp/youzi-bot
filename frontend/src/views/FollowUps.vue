<template>
  <div>
    <h2>快速跟进</h2>
    <div class="note">
      表格 + 看板双视图（06-ui-reference 3.2）：同一批数据，视图是筛选/分组的投影。
      拖拽改状态走状态机命令，非法转移被服务端拒绝。
    </div>

    <n-space style="margin-bottom: 12px">
      <n-button :type="view === 'table' ? 'primary' : 'default'" @click="view = 'table'">
        表格视图
      </n-button>
      <n-button :type="view === 'board' ? 'primary' : 'default'" @click="view = 'board'">
        看板视图
      </n-button>
      <n-button @click="load">刷新</n-button>
    </n-space>

    <div v-if="view === 'table'">
      <vxe-table border show-overflow="title" :data="rows" height="480">
        <vxe-column field="title" title="标题" min-width="220" />
        <vxe-column field="severity" title="严重度" width="90" />
        <vxe-column field="status" title="状态" width="110" />
        <vxe-column field="responsibility" title="责任归属" width="110" />
        <vxe-column field="reopen_count" title="被打回次数（派生）" width="150" />
      </vxe-table>
    </div>

    <div v-else class="board">
      <div v-for="col in columns" :key="col.key" class="col" :data-col="col.key">
        <h3>{{ col.title }}</h3>
        <VueDraggable
          v-model="board[col.key]"
          class="list"
          group="followup"
          :animation="150"
          @end="onDragEnd"
        >
          <div
            v-for="item in board[col.key]"
            :key="item.id"
            class="card"
            :data-fid="item.id"
            :data-status="item.status"
          >
            <n-tag size="small" :type="item.severity === 'P0' ? 'error' : 'default'">
              {{ item.severity }}
            </n-tag>
            {{ item.title }}
          </div>
        </VueDraggable>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { VueDraggable } from 'vue-draggable-plus'
import api from '../api/index.js'

const view = ref('table')
const rows = ref([])
const columns = [
  { key: '待处理', title: '待处理' },
  { key: '处理中', title: '处理中' },
  { key: '待确认', title: '待确认' },
  { key: '已关闭', title: '已关闭' },
]
const board = reactive({ 待处理: [], 处理中: [], 待确认: [], 已关闭: [] })

async function load() {
  rows.value = await api.followUps()
  for (const c of columns) board[c.key] = rows.value.filter((r) => r.status === c.key)
}

/**
 * 拖拽改状态必须走状态机命令，不能直接改字段。
 *
 * 不用库的私有事件字段（vue-draggable-plus 0.6 的事件只保证 `data` / `clonedData`，
 * 早先读的 `__draggable_context` 根本不存在 → 回调每次都 early return，
 * 看上去卡片换了列但库里的状态没变、也没跑命令）。
 * 这里改用模板自己写的 data-* 属性，不依赖库内部结构。
 */
const TRANSITIONS = {
  // 目标列 -> 该命令。来源列不在这里限：不合法的一律交给服务端状态机拒（409），
  // 前端只负责把服务端的拒绝提示出来并回滚视图。
  待确认: async (fid) => api.resolveFollowUp(fid, {}),
  已关闭: async (fid) => api.verifyFollowUp(fid, { passed: true }),
  处理中: async (fid) => api.verifyFollowUp(fid, { passed: false }),
}

/**
 * 拖拽落点应该看「鼠标在哪一列」，而不是 SortableJS 的 `e.to`。
 *
 * 原因：`e.to` 是它判定的可拖放列表元素。列表高度只有卡片高度（空列甚至是 0），
 * 而视觉上用户拖到的是整列（min-height 320px），于是：
 *   - 拖到空列中部 → 落不到列表上，SortableJS 直接回弹（静默无反应）；
 *   - 拖到列交界处 → 它把卡片塞进相邻列，于是发出了错但合法的命令（200）。
 * 改成按指针坐标找列，命中区 = 整列，与用户看到的一致。
 */
function columnAtPoint(x, y) {
  const cols = document.querySelectorAll('[data-col]')
  for (const el of cols) {
    const r = el.getBoundingClientRect()
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) {
      return el.dataset.col
    }
  }
  return null
}

async function onDragEnd(e) {
  const fid = e.item?.dataset?.fid
  const from = e.item?.dataset?.status
  if (!fid) {
    await load()
    return
  }
  // 指针对准的列优先；拿不到坐标时退回 DOM 结构（卡片所在列）
  const ev = e.originalEvent
  const byPointer =
    ev && typeof ev.clientX === 'number'
      ? columnAtPoint(ev.clientX, ev.clientY)
      : null
  const to = byPointer || e.to?.closest?.('[data-col]')?.dataset?.col
  // 没拖到别的列（同列内排序 / 松手仍在原列）：不动库，只刷视图
  if (!to || to === from) {
    await load()
    return
  }
  const run = TRANSITIONS[to]
  if (!run) {
    // 待处理列没有对应命令（状态机不支持回到待处理），回滚视图
    alert(`不支持把工单拖到「${to}」`)
    await load()
    return
  }
  try {
    await run(fid)
    await load()
  } catch (err) {
    // 非法转移（如 待处理 直接拖到 已关闭）由服务端拒绝，回滚视图并提示
    alert(`状态转移被拒：${err.message || err}`)
    await load()
  }
}

onMounted(load)
</script>

<style scoped>
.board {
  display: flex;
  gap: 12px;
}
.col {
  flex: 1;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 6px;
  padding: 8px;
  min-height: 320px;
}
.col h3 {
  font-size: 13px;
  margin: 0 0 8px;
}
/* 列表撑满整列：可拖放面积 = 用户看到的那一列（否则空列只有 0 高度，拖上去没反应） */
.list {
  min-height: 260px;
  height: calc(100% - 28px);
}
.card {
  border: 1px solid #ddd;
  border-radius: 4px;
  padding: 8px;
  margin-bottom: 6px;
  background: #fafafa;
  cursor: grab;
  font-size: 13px;
}
</style>
