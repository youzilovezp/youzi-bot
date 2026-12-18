<template>
  <!-- 进展流水 Tab：只增不改的时间线 -->
  <div>
    <h3>进展流水</h3>
    <p class="note">只增不改（没有编辑与删除入口），倒序排列。</p>

    <n-space style="margin-bottom: 12px">
      <n-input
        v-model:value="body"
        type="textarea"
        placeholder="写一条进展（如：完成接口联调，等 QA 复验）"
        style="width: 420px"
        :rows="2"
      />
      <n-button type="primary" @click="submit">记一条</n-button>
    </n-space>

    <n-empty v-if="!entries.length" description="还没有进展记录" />
    <n-timeline v-else>
      <n-timeline-item
        v-for="e in entries"
        :key="e.id"
        :title="e.author_name || '—'"
        :content="e.body"
        :time="formatTime(e.created_at)"
      />
    </n-timeline>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import api from '../../api/index.js'

const props = defineProps({ projectId: { type: String, required: true } })

const entries = ref([])
const body = ref('')

async function load() {
  entries.value = await api.projectProgress(props.projectId)
}

function formatTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toLocaleString('zh-CN', { hour12: false })
}

async function submit() {
  if (!body.value.trim()) return
  try {
    await api.addProgress(props.projectId, { body: body.value })
    body.value = ''
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

watch(() => props.projectId, load, { immediate: true })
defineExpose({ load })
</script>
