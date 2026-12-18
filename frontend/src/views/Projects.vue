<template>
  <div>
    <h2>项目台账</h2>
    <div class="note">表格视图；健康度信号做成列，可按风险排序。</div>

    <n-space style="margin-bottom: 12px">
      <n-button @click="load">刷新</n-button>
      <n-button type="primary" @click="openCreate">建项目</n-button>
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

    <!-- 建项目：只有 PM / lead 能建（06 §3.1 项目台账可维护） -->
    <n-modal v-model:show="createModal">
      <n-card title="建项目" style="width: 560px">
        <div class="note">PM 建项目时默认自己是负责人；lead 可另选 PM。</div>
        <n-space vertical style="margin-top: 10px">
          <n-input v-model:value="form.name" placeholder="项目名（必填，≤200 字）" />
          <n-input
            v-model:value="form.description"
            type="textarea"
            :rows="2"
            placeholder="项目说明（可选）"
          />
          <n-select
            v-if="isLead"
            v-model:value="form.pm_id"
            :options="pmOptions"
            placeholder="指定 PM（可选）"
            clearable
          />
        </n-space>
        <n-space style="margin-top: 12px">
          <n-button type="primary" @click="submitCreate">创建</n-button>
          <n-button @click="createModal = false">取消</n-button>
        </n-space>
      </n-card>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api/index.js'

const router = useRouter()
const rows = ref([])
const loading = ref(false)
const createModal = ref(false)
const pmOptions = ref([])
const me = ref(null)

const form = reactive({ name: '', description: '', pm_id: null })

const isLead = computed(() => me.value && me.value.role === 'lead')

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

async function loadMe() {
  try {
    me.value = await api.me()
  } catch {
    me.value = null
  }
}

async function openCreate() {
  form.name = ''
  form.description = ''
  form.pm_id = null
  if (isLead.value) {
    try {
      const pms = await api.users('pm')
      pmOptions.value = pms.map((u) => ({ label: u.name, value: u.id }))
    } catch (e) {
      console.error(e)
    }
  }
  createModal.value = true
}

async function submitCreate() {
  if (!form.name.trim()) {
    alert('项目名不能为空')
    return
  }
  try {
    await api.createProject({
      name: form.name.trim(),
      description: form.description || null,
      pm_id: isLead.value ? form.pm_id || null : null,
    })
    createModal.value = false
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

function openDetail(row) {
  router.push(`/projects/${row.id}`)
}

onMounted(() => {
  load()
  loadMe()
})
</script>
