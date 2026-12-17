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
      <div v-for="col in columns" :key="col.key" class="col">
        <h3>{{ col.title }}</h3>
        <VueDraggable
          v-model="board[col.key]"
          group="followup"
          :animation="150"
          @end="onDragEnd"
        >
          <div v-for="item in board[col.key]" :key="item.id" class="card">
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
 * 拖拽改状态必须走命令，不能直接改字段。
 * 这里只处理「待确认 -> 已关闭（通过）」与「提交复验（→待确认）」两条；
 * 其余转移服务端会 409 拒绝并回滚视图。
 */
async function onDragEnd(e) {
  const item = e.item.__draggable_context?.element
  const from = e.from.__draggable_context?.element
  if (!item) return
  try {
    if (item.status === '待处理' || item.status === '处理中') {
      await api.resolveFollowUp(item.id, {})
    } else if (item.status === '待确认') {
      await api.verifyFollowUp(item.id, { passed: true })
    } else {
      // 已关闭是终态，不允许再拖（服务端也会拒）
      await load()
      return
    }
    await load()
  } catch (err) {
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
