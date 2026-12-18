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

async function onDragEnd(e) {
  const fid = e.item?.dataset?.fid
  const from = e.item?.dataset?.status
  const to = e.to?.closest?.('[data-col]')?.dataset?.col
  // 没拖到别的列（同列内排序）或没拿到上下文：不动库，只刷新
  if (!fid || !to || to === from) {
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
