<template>
  <!-- 需求文档 Tab：索引入口 + 验收时的版本快照口径 -->
  <div>
    <h3>需求文档</h3>
    <p class="note">
      正文在外部系统（飞书文档等），这里只登记索引（标题 / 链接 / 版本）。
      验收提交时会把当时的文档版本写进轮次快照（doc_version），事后追溯有据。
    </p>

    <n-space style="margin-bottom: 12px">
      <n-input v-model:value="form.title" placeholder="文档标题" style="width: 200px" />
      <n-input v-model:value="form.url" placeholder="文档链接" style="width: 280px" />
      <n-input v-model:value="form.version" placeholder="版本（如 v1.2）" style="width: 130px" />
      <n-button type="primary" @click="submit">登记文档</n-button>
    </n-space>

    <vxe-table border show-overflow="title" :data="docs" height="320">
      <vxe-column field="title" title="标题" min-width="200" />
      <vxe-column field="version" title="版本" width="100" />
      <vxe-column field="owner_name" title="负责人" width="110" />
      <vxe-column field="updated_at" title="更新时间" width="200" />
      <vxe-column title="打开" width="130">
        <template #default="{ row }">
          <a :href="row.url" target="_blank" rel="noopener">打开原文</a>
        </template>
      </vxe-column>
    </vxe-table>
  </div>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import api from '../../api/index.js'

const props = defineProps({ projectId: { type: String, required: true } })

const docs = ref([])
const form = reactive({ title: '', url: '', version: '' })

async function load() {
  docs.value = await api.projectDocs(props.projectId)
}

async function submit() {
  if (!form.title.trim() || !form.url.trim()) return
  try {
    await api.addDoc(props.projectId, {
      title: form.title,
      url: form.url,
      version: form.version || null,
    })
    form.title = ''
    form.url = ''
    form.version = ''
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

watch(() => props.projectId, load, { immediate: true })
defineExpose({ load })
</script>
