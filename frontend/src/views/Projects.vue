<template>
  <div>
    <h2>项目台账</h2>
    <div class="note">表格视图；健康度信号做成列，可按风险排序。</div>

    <n-space style="margin-bottom: 12px">
      <n-button @click="load">刷新</n-button>
    </n-space>

    <!-- vxe-table 主界面。注意 show-overflow="title"，不注册 VxeTooltip -->
    <n-spin :show="loading">
      <vxe-table border show-overflow="title" :data="rows" :height="420">
      <vxe-column field="name" title="项目名" min-width="200" />
      <vxe-column field="pm_id" title="PM" width="120" />
      <vxe-column field="id" title="ID" width="260" />
      <vxe-column title="操作" width="120">
        <template #default="{ row }">
          <n-button size="small" @click="openDetail(row)">详情</n-button>
        </template>
      </vxe-column>
    </vxe-table>
    </n-spin>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api/index.js'

const router = useRouter()
const rows = ref([])
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    rows.value = await api.projects()
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

function openDetail(row) {
  router.push(`/projects/${row.id}`)
}

onMounted(load)
</script>
