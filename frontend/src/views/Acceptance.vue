<template>
  <div>
    <h2>验收</h2>
    <div class="note">
      待我验收 / 全部轮次（06-ui-reference 第 2 节：主导航一级入口之一）。
      判打回 / 判通过只在这里或项目详情里做，都要走命令接口。
    </div>

    <n-space style="margin-bottom: 12px">
      <n-button :type="filter === 'pending' ? 'primary' : 'default'" @click="setFilter('pending')">
        待验收
      </n-button>
      <n-button :type="filter === 'all' ? 'primary' : 'default'" @click="setFilter('all')">
        全部轮次
      </n-button>
      <n-button @click="load">刷新</n-button>
    </n-space>

    <n-spin :show="loading">
      <vxe-table border show-overflow="title" :data="rows" height="480">
      <vxe-column field="round_no" title="轮次" width="80" />
      <vxe-column field="project_name" title="项目" min-width="200" />
      <vxe-column field="doc_version" title="依据文档版本" width="130" />
      <vxe-column field="submitted_at" title="提交时间" min-width="190" />
      <vxe-column field="result" title="结论" width="100" />
      <vxe-column title="操作" width="200">
        <template #default="{ row }">
          <template v-if="row.result === '待验收'">
            <n-button size="small" @click="openReject(row)">判打回</n-button>
            <n-button
              size="small"
              type="primary"
              style="margin-left: 6px"
              @click="onPass(row)"
            >
              判通过
            </n-button>
          </template>
          <span v-else class="note">终态</span>
        </template>
      </vxe-column>
    </vxe-table>
    </n-spin>

    <!-- 判打回原子表单 -->
    <n-modal v-model:show="rejectModal">
      <n-card title="判打回" style="width: 680px">
        <div class="note">一轮一结论 + n 条问题（责任归属在问题级）。</div>
        <n-input v-model:value="rejectForm.summary" placeholder="打回摘要" />
        <div v-for="(issue, i) in rejectForm.issues" :key="i" style="margin-top: 8px">
          <n-space>
            <n-input v-model:value="issue.title" placeholder="问题标题" style="width: 260px" />
            <n-select
              v-model:value="issue.severity"
              :options="severityOptions"
              style="width: 100px"
            />
            <n-select
              v-model:value="issue.responsibility"
              :options="responsibilityOptions"
              style="width: 130px"
            />
          </n-space>
        </div>
        <n-space style="margin-top: 12px">
          <n-button @click="addIssue">+ 加一条问题</n-button>
          <n-button type="primary" @click="submitReject">提交打回</n-button>
          <n-button @click="rejectModal = false">取消</n-button>
        </n-space>
      </n-card>
    </n-modal>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import api from '../api/index.js'

const filter = ref('pending')
const rows = ref([])
const loading = ref(false)
const rejectModal = ref(false)
const currentRound = ref(null)

const severityOptions = ['P0', 'P1', 'P2', 'P3'].map((v) => ({ label: v, value: v }))
const responsibilityOptions = ['研发', '需求', '环境', '第三方'].map((v) => ({
  label: v,
  value: v,
}))
const rejectForm = reactive({
  summary: '',
  issues: [{ title: '', severity: 'P2', responsibility: '研发' }],
})

function setFilter(v) {
  filter.value = v
  load()
}

function addIssue() {
  rejectForm.issues.push({ title: '', severity: 'P2', responsibility: '研发' })
}

function openReject(row) {
  currentRound.value = row
  rejectForm.summary = ''
  rejectForm.issues = [{ title: '', severity: 'P2', responsibility: '研发' }]
  rejectModal.value = true
}

async function submitReject() {
  try {
    await api.rejectRound(currentRound.value.id, {
      issues: rejectForm.issues.filter((i) => i.title.trim()),
      summary: rejectForm.summary || null,
    })
    rejectModal.value = false
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function onPass(row) {
  if (!confirm(`确认判通过第 ${row.round_no} 轮？通过后不可再打回。`)) return
  try {
    await api.passRound(row.id)
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function load() {
  loading.value = true
  try {
    rows.value = await api.rounds(filter.value)
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>
