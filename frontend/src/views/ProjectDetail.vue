<template>
  <div>
    <h2>项目详情</h2>
    <div class="note">5 个 Tab：概览 / 需求文档 / 验收轮次 / 快速跟进 / 进展流水（06-ui-reference 第 2 节）</div>

    <n-tabs type="line" :value="tab" @update:value="(v) => (tab = v)">
      <n-tab name="overview">概览</n-tab>
      <n-tab name="docs">需求文档</n-tab>
      <n-tab name="rounds">验收轮次</n-tab>
      <n-tab name="followups">快速跟进</n-tab>
      <n-tab name="progress">进展流水</n-tab>
    </n-tabs>

    <div style="margin-top: 16px">
      <div v-if="tab === 'rounds'">
        <h3>验收轮次</h3>
        <vxe-table border show-overflow="title" :data="rounds" height="300">
          <vxe-column field="round_no" title="轮次" width="80" />
          <vxe-column field="result" title="结论" width="100" />
          <vxe-column field="doc_version" title="依据文档版本" width="140" />
          <vxe-column field="submitted_at" title="提交时间" min-width="200" />
          <vxe-column title="操作" width="140">
            <template #default="{ row }">
              <n-button
                v-if="row.result === '待验收'"
                size="small"
                type="primary"
                @click="openReject(row)"
              >
                判打回
              </n-button>
            </template>
          </vxe-column>
        </vxe-table>
      </div>

      <div v-else-if="tab === 'followups'">
        <h3>快速跟进</h3>
        <vxe-table border show-overflow="title" :data="followUps" height="360">
          <vxe-column field="title" title="标题" min-width="200" />
          <vxe-column field="severity" title="严重度" width="90" />
          <vxe-column field="status" title="状态" width="100" />
          <vxe-column field="responsibility" title="责任归属" width="100" />
          <vxe-column field="reopen_count" title="被打回次数" width="110" />
          <vxe-column title="操作" width="180">
            <template #default="{ row }">
              <n-button size="small" @click="resolve(row)">提交复验</n-button>
              <n-button
                v-if="row.status === '待确认'"
                size="small"
                type="primary"
                @click="verify(row, true)"
                style="margin-left: 6px"
              >
                通过
              </n-button>
            </template>
          </vxe-column>
        </vxe-table>
      </div>

      <div v-else-if="tab === 'overview'">
        <OverviewTab :project-id="projectId" ref="overviewRef" @changed="load" />
      </div>

      <div v-else-if="tab === 'docs'">
        <DocsTab :project-id="projectId" ref="docsRef" />
      </div>

      <div v-else>
        <ProgressTab :project-id="projectId" ref="progressRef" />
      </div>
    </div>

    <!-- 判打回：原子表单（一轮一结论 + n 条问题，每条带责任归属与严重度） -->
    <n-modal v-model:show="rejectModal">
      <n-card title="判打回" style="width: 640px">
        <div class="note">
          提交后原子写入：rejection（结论）+ n 条 follow_up（问题级责任）+ 通知。
          本操作会通知责任研发。
        </div>
        <n-input v-model:value="rejectForm.summary" placeholder="打回摘要" />
        <div v-for="(issue, i) in rejectForm.issues" :key="i" style="margin-top: 8px">
          <n-space>
            <n-input v-model:value="issue.title" placeholder="问题标题" style="width: 240px" />
            <n-select
              v-model:value="issue.severity"
              :options="severityOptions"
              style="width: 90px"
            />
            <n-select
              v-model:value="issue.responsibility"
              :options="responsibilityOptions"
              style="width: 110px"
            />
            <n-select
              v-model:value="issue.assignee_id"
              :options="assigneeOptions"
              placeholder="负责人"
              clearable
              style="width: 130px"
            />
          </n-space>
        </div>
        <div class="note" style="margin-top: 10px">
          本操作会通知：{{ notifyTargets }}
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
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api/index.js'
import OverviewTab from './tabs/OverviewTab.vue'
import DocsTab from './tabs/DocsTab.vue'
import ProgressTab from './tabs/ProgressTab.vue'

const route = useRoute()
const projectId = route.params.id
const tab = ref('rounds')
const rounds = ref([])
const followUps = ref([])
const rejectModal = ref(false)
const currentRound = ref(null)

const severityOptions = ['P0', 'P1', 'P2', 'P3'].map((v) => ({ label: v, value: v }))
const responsibilityOptions = ['研发', '需求', '环境', '第三方'].map((v) => ({
  label: v,
  value: v,
}))
// 负责人下拉候选：全部研发（打回时可能指给非接手人）
const assigneeOptions = ref([])
const overviewRef = ref(null)
const docsRef = ref(null)
const progressRef = ref(null)

const rejectForm = reactive({
  summary: '',
  issues: [{ title: '', severity: 'P2', responsibility: '研发', assignee_id: null }],
})

function emptyIssue() {
  return { title: '', severity: 'P2', responsibility: '研发', assignee_id: null }
}

// 「本操作会通知 XX」：选了负责人就点名，没选则说明按项目归属通知
// （06-ui-reference §3.5 要求判打回表单明确告知通知对象）
const notifyTargets = computed(() => {
  const names = rejectForm.issues
    .map((i) => i.assignee_id)
    .filter(Boolean)
    .map((id) => {
      const opt = assigneeOptions.value.find((o) => o.value === id)
      return opt ? opt.label : id
    })
  const uniq = [...new Set(names)]
  return uniq.length ? uniq.join('、') : '该项目的接手研发（未指定负责人时按项目归属通知）'
})

function addIssue() {
  rejectForm.issues.push(emptyIssue())
}

function openReject(row) {
  currentRound.value = row
  rejectForm.summary = ''
  rejectForm.issues = [emptyIssue()]
  rejectModal.value = true
}

async function submitReject() {
  const issues = rejectForm.issues
    .filter((i) => i.title.trim())
    .map((i) => ({
      title: i.title.trim(),
      severity: i.severity,
      responsibility: i.responsibility,
      assignee_id: i.assignee_id || null,
    }))
  if (!issues.length) {
    alert('至少填一条问题')
    return
  }
  try {
    await api.rejectRound(currentRound.value.id, {
      issues,
      summary: rejectForm.summary || null,
    })
    rejectModal.value = false
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function resolve(row) {
  try {
    await api.resolveFollowUp(row.id, {})
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function verify(row, passed) {
  try {
    await api.verifyFollowUp(row.id, { passed })
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function load() {
  rounds.value = await api.projectRounds(projectId)
  followUps.value = await api.followUps({ project_id: projectId })
}

async function loadAssignees() {
  try {
    const devs = await api.users('dev')
    assigneeOptions.value = devs.map((u) => ({ label: u.name, value: u.id }))
  } catch (e) {
    console.error(e)
  }
}

onMounted(() => {
  load()
  loadAssignees()
})
</script>
