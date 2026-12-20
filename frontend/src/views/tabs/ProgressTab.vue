<template>
  <!-- 进展流水 Tab：只增不改的时间线 -->
  <div>
    <h3 class="pm-section-title">进展流水</h3>

    <div class="inline-form filter-card progress-form">
      <div style="flex: 1; min-width: 260px">
        <label class="field-label" for="progress-body">进展内容</label>
        <n-input
          :input-props="{ id: 'progress-body' }"
          v-model:value="body"
          type="textarea"
          placeholder="写一条进展（如：完成接口联调，等 QA 复验）"
          :rows="2"
        />
      </div>
      <n-button
        type="primary"
        :loading="submitting"
        :disabled="submitting"
        @click="submit"
      >
        记一条
      </n-button>
    </div>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <span v-if="entries.length" class="note" style="margin: 0">（显示的是上一次的数据）</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <n-spin :show="loading" :delay="SPIN_DELAY_MS">
      <n-empty v-if="!entries.length" :description="emptyText" />
      <div v-else class="pm-card progress-panel">
        <n-timeline>
          <n-timeline-item
            v-for="e in entries"
            :key="e.id"
            :title="e.author_name || '—'"
            :content="e.body"
            :time="formatDateTime(e.created_at)"
          />
        </n-timeline>
      </div>
    </n-spin>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../../api/index.js'
import { errorText, notify } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'
import { SPIN_DELAY_MS } from '../../utils/spin.js'

const props = defineProps({ projectId: { type: String, required: true } })

const entries = ref([])
const body = ref('')
const loadError = ref(null)
const loading = ref(false)
const submitting = ref(false)

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  return '还没有进展记录。写第一条，团队就知道项目现在推进到哪了。'
})

let seq = 0
async function load() {
  const mine = ++seq
  loading.value = true
  try {
    const res = await api.projectProgress(props.projectId)
    if (mine !== seq) return
    entries.value = res
    loadError.value = null
  } catch (e) {
    if (mine !== seq) return
    loadError.value = e
    notify.error(e)
  } finally {
    if (mine === seq) loading.value = false
  }
}

async function submit() {
  if (submitting.value) return
  if (!body.value.trim()) return
  submitting.value = true
  try {
    await api.addProgress(props.projectId, { body: body.value.trim() })
    body.value = ''
    notify.success('已记录')
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.projectId,
  () => {
    entries.value = []
    load()
  },
  { immediate: true }
)
defineExpose({ load })
</script>

<style scoped>
.progress-form {
  align-items: center;
}
/* 扁平工具条里标签与控件同一行：标签不许被挤压换行，textarea 占满剩余宽度 */
.progress-form > div {
  flex: 1;
  min-width: 260px;
  flex-wrap: nowrap;
}
.progress-form .field-label {
  flex: none;
  white-space: nowrap;
}
.progress-form :deep(.n-input) {
  flex: 1;
  min-width: 0;
  width: auto;
}
.progress-panel {
  padding: var(--pm-gap-20) var(--pm-gap-24);
}
.progress-panel :deep(.n-timeline-item-content__title) {
  font-weight: 600;
  color: var(--pm-ink);
}
.progress-panel :deep(.n-timeline-item-content__content) {
  color: var(--pm-ink-soft);
  line-height: 1.65;
}
.progress-panel :deep(.n-timeline-item-content__time) {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  font-variant-numeric: tabular-nums;
}
</style>
