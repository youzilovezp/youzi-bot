<template>
  <!-- 测试执行记录（test_run）：「测试了几次」的执行口径（docs/01 3.4 双口径）
       验收轮次 Tab 里展示：上面是按轮次汇总，下面是逐条执行明细。
       登记时选轮次 + 类型，提交后刷新汇总与明细。 -->
  <div class="test-runs">
    <div class="note" style="margin-bottom: 8px">
      「测试了几次」有双口径（docs/01 §3.4）：<b>验收口径</b>是产品验收了几轮
      （上方表格的轮次列），<b>执行口径</b>是实际跑了多少次测试——一轮里可以跑多次。
      下面按轮次列出每次执行。
    </div>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <n-button size="small" @click="load">重试</n-button>
    </div>

    <!-- 登记一次测试 -->
    <div class="inline-form">
      <div>
        <span class="field-label">所属轮次</span>
        <n-select
          v-model:value="form.round_id"
          :options="roundOptions"
          :disabled="!roundOptions.length"
          aria-label="所属轮次"
          style="width: 170px"
        />
      </div>
      <div>
        <span class="field-label">测试类型</span>
        <n-select
          v-model:value="form.type"
          :options="typeOptions"
          aria-label="测试类型"
          style="width: 120px"
        />
      </div>
      <div>
        <label class="field-label" for="run-result">结果说明</label>
        <n-input
          :input-props="{ id: 'run-result' }"
          v-model:value="form.result"
          placeholder="如：通过 / 2 个缺陷"
          style="width: 180px"
        />
      </div>
      <div>
        <label class="field-label" for="run-evidence">证据链接</label>
        <n-input
          :input-props="{ id: 'run-evidence' }"
          v-model:value="form.evidence_url"
          placeholder="https://…（可选）"
          style="width: 220px"
        />
      </div>
      <div>
        <label class="field-label" for="run-ref">外部引用</label>
        <n-input
          :input-props="{ id: 'run-ref' }"
          v-model:value="form.external_ref"
          placeholder="CI run id（可选）"
          style="width: 160px"
        />
      </div>
      <n-button
        type="primary"
        :loading="submitting"
        :disabled="submitting || !roundOptions.length"
        @click="submit"
      >
        登记这次测试
      </n-button>
    </div>
    <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>

    <vxe-table
      border
      show-overflow="title"
      :data="rows"
      height="260"
      :empty-text="emptyText"
    >
      <vxe-column field="round_no" title="轮次" width="80" />
      <vxe-column field="type" title="类型" width="90" />
      <vxe-column field="result" title="结果" min-width="160">
        <template #default="{ row }">{{ row.result || '—' }}</template>
      </vxe-column>
      <vxe-column field="runner_name" title="执行人" width="110">
        <template #default="{ row }">{{ row.runner_name || '—' }}</template>
      </vxe-column>
      <vxe-column
        field="at"
        title="时间"
        width="190"
        :formatter="({ cellValue }) => formatDateTime(cellValue)"
      />
      <vxe-column title="证据" min-width="150">
        <template #default="{ row }">
          <a v-if="row.evidence_url" :href="row.evidence_url" target="_blank" rel="noopener">
            打开<span class="sr-only">（新窗口）</span>
          </a>
          <span v-else class="note" style="margin: 0">—</span>
        </template>
      </vxe-column>
      <vxe-column field="external_ref" title="外部引用" width="140">
        <template #default="{ row }">{{ row.external_ref || '—' }}</template>
      </vxe-column>
    </vxe-table>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../../api/index.js'
import { errorText, notify } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'

const props = defineProps({
  projectId: { type: String, required: true },
  rounds: { type: Array, default: () => [] },
})
const emit = defineEmits(['changed'])

const runs = ref([])
const loading = ref(false)
const loadError = ref(null)
const submitting = ref(false)
const formError = ref('')
const form = reactive({
  round_id: '',
  type: '自测',
  result: '',
  evidence_url: '',
  external_ref: '',
})

const typeOptions = [
  { label: '自测', value: '自测' },
  { label: '验收', value: '验收' },
  { label: '自动化', value: '自动化' },
]

const roundOptions = computed(() =>
  props.rounds.map((r) => ({
    label: `第 ${r.round_no} 轮（${r.result}）`,
    value: r.id,
  }))
)

/** 明细行：把 round_no 拼进去，表格不用再查轮次 */
const rows = computed(() =>
  runs.value.map((t) => ({
    ...t,
    round_no: t.round_no ?? '',
  }))
)

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  return '还没有登记任何测试执行。研发自测、验收执行、自动化跑批都可以登记在这里。'
})

let seq = 0
async function load() {
  const mine = ++seq
  loading.value = true
  try {
    // 逐轮拉取：接口是按轮的（/rounds/{id}/runs）
    const all = []
    for (const r of props.rounds) {
      const res = await api.roundRuns(r.id)
      for (const t of res) all.push({ ...t, round_no: r.round_no })
    }
    if (mine !== seq) return
    runs.value = all
    loadError.value = null
  } catch (e) {
    if (mine !== seq) return
    loadError.value = e
  } finally {
    if (mine === seq) loading.value = false
  }
}

async function submit() {
  if (submitting.value) return
  formError.value = ''
  if (!form.round_id) {
    formError.value = '先选所属轮次'
    return
  }
  submitting.value = true
  try {
    await api.recordTestRun({
      round_id: form.round_id,
      type: form.type,
      result: form.result.trim() || null,
      evidence_url: form.evidence_url.trim() || null,
      external_ref: form.external_ref.trim() || null,
    })
    notify.success('已登记一次测试')
    form.result = ''
    form.evidence_url = ''
    form.external_ref = ''
    await load()
    emit('changed')
  } catch (e) {
    formError.value = errorText(e)
  } finally {
    submitting.value = false
  }
}

watch(
  () => props.rounds,
  (rounds) => {
    // 默认选中最近一轮
    if (!form.round_id && rounds.length) {
      form.round_id = rounds[rounds.length - 1].id
    }
    load()
  },
  { immediate: true, deep: false }
)
defineExpose({ load })
</script>

<style scoped>
.inline-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.5rem;
  margin-bottom: 10px;
}
</style>
