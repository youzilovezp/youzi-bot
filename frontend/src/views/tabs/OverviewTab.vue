<template>
  <!-- 概览 Tab：阶段（派生）+ 健康度 + 里程碑 + 阻塞 + 接手 -->
  <div v-if="data">
    <h3>概览</h3>

    <n-space style="margin-bottom: 12px" align="center">
      <n-tag type="info" size="large">当前阶段：{{ data.stage }}</n-tag>
      <span class="note">阶段由轮次与里程碑派生，不手工维护</span>
    </n-space>

    <!-- 健康度信号：可排序的数值，不用颜色块 -->
    <n-space style="margin-bottom: 16px">
      <n-card size="small" title="未关闭 P0/P1" style="width: 150px">
        <span style="font-size: 22px">{{ data.health.open_high_severity }}</span>
      </n-card>
      <n-card size="small" title="逾期里程碑" style="width: 150px">
        <span style="font-size: 22px">{{ data.health.overdue_milestones }}</span>
      </n-card>
      <n-card size="small" title="停留天数" style="width: 150px">
        <span style="font-size: 22px">{{ data.health.stay_days ?? '—' }}</span>
      </n-card>
    </n-space>

    <h4>里程碑</h4>
    <n-space style="margin-bottom: 8px">
      <n-input v-model:value="msForm.name" placeholder="里程碑名" style="width: 200px" />
      <n-input v-model:value="msForm.planned_at" placeholder="计划日期 YYYY-MM-DD" style="width: 190px" />
      <n-button type="primary" @click="submitMilestone">加里程碑</n-button>
    </n-space>
    <vxe-table border show-overflow="title" :data="data.milestones" height="220">
      <vxe-column field="name" title="名称" min-width="180" />
      <vxe-column field="status" title="状态" width="100" />
      <vxe-column field="planned_at" title="计划" width="130" />
      <vxe-column field="actual_at" title="实际" width="130" />
      <vxe-column title="操作" width="130">
        <template #default="{ row }">
          <n-button
            v-if="row.status === '未开始'"
            size="small"
            @click="moveMilestone(row, '进行中')"
          >
            开始
          </n-button>
          <n-button
            v-else-if="row.status === '进行中'"
            size="small"
            type="primary"
            @click="moveMilestone(row, '已完成')"
          >
            完成
          </n-button>
        </template>
      </vxe-column>
    </vxe-table>

    <h4 style="margin-top: 16px">阻塞项</h4>
    <n-space style="margin-bottom: 8px">
      <n-input v-model:value="blkForm.title" placeholder="阻塞描述" style="width: 240px" />
      <n-select
        v-model:value="blkForm.level"
        :options="levelOptions"
        style="width: 100px"
      />
      <n-button type="primary" @click="submitBlocker">登记阻塞</n-button>
    </n-space>
    <vxe-table border show-overflow="title" :data="data.blockers" height="200">
      <vxe-column field="title" title="描述" min-width="200" />
      <vxe-column field="level" title="级别" width="80" />
      <vxe-column field="owner_name" title="负责人" width="110" />
      <vxe-column field="raised_at" title="登记时间" width="200" />
      <vxe-column title="操作" width="110">
        <template #default="{ row }">
          <n-button
            v-if="!row.cleared_at"
            size="small"
            @click="clearBlocker(row)"
          >
            解除
          </n-button>
          <span v-else class="note">已解除</span>
        </template>
      </vxe-column>
    </vxe-table>

    <h4 style="margin-top: 16px">接手记录</h4>
    <n-space style="margin-bottom: 8px">
      <n-select
        v-model:value="asgForm.dev_id"
        :options="devOptions"
        placeholder="选研发"
        style="width: 180px"
      />
      <n-select v-model:value="asgForm.role" :options="roleOptions" style="width: 110px" />
      <n-button type="primary" @click="submitAssignment">指派</n-button>
    </n-space>
    <vxe-table border show-overflow="title" :data="data.assignments" height="180">
      <vxe-column field="dev_name" title="研发" width="120" />
      <vxe-column field="role" title="角色" width="90" />
      <vxe-column field="assigned_at" title="接手时间" min-width="180" />
      <vxe-column field="ended_at" title="结束时间" min-width="180" />
      <vxe-column title="操作" width="110">
        <template #default="{ row }">
          <n-button v-if="row.in_hand" size="small" @click="endAsg(row)">结束</n-button>
          <span v-else class="note">已结束</span>
        </template>
      </vxe-column>
    </vxe-table>
  </div>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import api from '../../api/index.js'

const props = defineProps({ projectId: { type: String, required: true } })
const emit = defineEmits(['changed'])

const data = ref(null)
const devOptions = ref([])
const levelOptions = ['高', '中', '低'].map((v) => ({ label: v, value: v }))
const roleOptions = ['主责', '协作'].map((v) => ({ label: v, value: v }))

const msForm = reactive({ name: '', planned_at: '' })
const blkForm = reactive({ title: '', level: '中' })
const asgForm = reactive({ dev_id: null, role: '主责' })

async function load() {
  data.value = await api.projectOverview(props.projectId)
}

async function loadDevs() {
  devOptions.value = (await api.users('dev')).map((u) => ({ label: u.name, value: u.id }))
}

async function submitMilestone() {
  if (!msForm.name.trim()) return
  try {
    await api.addMilestone(props.projectId, {
      name: msForm.name,
      planned_at: msForm.planned_at || null,
    })
    msForm.name = ''
    msForm.planned_at = ''
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function moveMilestone(row, target) {
  try {
    await api.milestone(row.id, target)
    await load()
    emit('changed')
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function submitBlocker() {
  if (!blkForm.title.trim()) return
  try {
    await api.addBlocker(props.projectId, { title: blkForm.title, level: blkForm.level })
    blkForm.title = ''
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function clearBlocker(row) {
  try {
    await api.clearBlocker(row.id)
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function submitAssignment() {
  if (!asgForm.dev_id) return
  try {
    await api.assignDev(props.projectId, { dev_id: asgForm.dev_id, role: asgForm.role })
    asgForm.dev_id = null
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function endAsg(row) {
  try {
    await api.endAssignment(row.id)
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

watch(
  () => props.projectId,
  () => {
    load()
    loadDevs()
  },
  { immediate: true }
)

defineExpose({ load })
</script>
