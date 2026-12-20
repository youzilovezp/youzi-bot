<template>
  <!-- lead 纠错页：集中列出「可以纠的东西」，逐条改。

       为什么单独一页而不是把按钮塞进各个列表：
       纠错是 lead 的**专项动作**（改业绩口径 + 留审计），不是日常操作。
       放在列表里会让「开始处理 / 提交复验」这些高频按钮里混着一个低频高风险
       按钮，容易误点；独立页也天然满足「非 lead 看不到入口」。

       页面只对 lead 开放（路由守卫 + 后端接口都只有 lead 能改）。 -->
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">纠错</h2>
        <p class="pm-page-sub">
          改业绩口径（责任归属、严重度、修复/验证时间、打回时间）。原值不覆盖，另写新记录并留审计。
        </p>
      </div>
    </header>

    <div v-if="!isLead" class="retry-bar" role="alert">
      <span>纠错是 lead 的专属操作。当前账号（{{ meName }}）不能纠错。</span>
    </div>

    <template v-else>
      <n-tabs type="line" animated :value="activeTab" @update:value="setTab">
        <n-tab-pane name="followups" tab="工单纠错">
          <div class="corr-pane">
            <div class="corr-toolbar">
              <n-button :loading="loadingFollowUps" @click="loadFollowUps">刷新</n-button>
            </div>

            <div v-if="followUpsError" class="retry-bar" role="alert">
              <span>加载失败：{{ errorText(followUpsError) }}</span>
              <n-button size="small" @click="loadFollowUps">重试</n-button>
            </div>

            <div class="table-panel">
            <vxe-table
              ref="correctionsFollowUpsTable"
              show-overflow="title"
              :data="followUps"
              :height="followUpsHeight"
              :empty-text="followUpsEmpty"
            >
              <vxe-column field="title" title="工单" min-width="200" />
              <vxe-column field="project_name" title="项目" min-width="170">
                <template #default="{ row }">{{ row.project_name || '—' }}</template>
              </vxe-column>
              <vxe-column field="assignee_name" title="负责人" width="78">
                <template #default="{ row }">{{ row.assignee_name || '—' }}</template>
              </vxe-column>
              <vxe-column field="responsibility" title="责任归属" width="84">
                <template #default="{ row }">{{ row.responsibility || '—' }}</template>
              </vxe-column>
              <vxe-column field="severity" title="严重度" width="74">
                <template #default="{ row }">
                  <span class="prio-badge" :class="`pm-prio--${row.severity || 'P3'}`">
                    {{ row.severity || '—' }}
                  </span>
                </template>
              </vxe-column>
              <vxe-column field="status" title="状态" width="96">
                <template #default="{ row }">
                  <span class="stage-pill" :class="`stage-pill--${row.status}`">
                    <i class="pm-dot" aria-hidden="true" />
                    {{ row.status }}
                  </span>
                </template>
              </vxe-column>
              <vxe-column field="resolved_at" title="修复时间" width="166">
                <template #default="{ row }">
                  <span class="tabular-nums">{{ formatDateTime(row.resolved_at) }}</span>
                </template>
              </vxe-column>
              <vxe-column field="verified_at" title="验证时间" width="166">
                <template #default="{ row }">
                  <span class="tabular-nums">{{ formatDateTime(row.verified_at) }}</span>
                </template>
              </vxe-column>
              <vxe-column title="操作" width="72">
                <template #default="{ row }">
                  <n-button
                    size="small"
                    :aria-label="`纠错 ${row.title}`"
                    @click="openFollowUp(row)"
                  >
                    纠错
                  </n-button>
                </template>
              </vxe-column>
            </vxe-table>
            </div>
          </div>
        </n-tab-pane>

        <n-tab-pane name="rejections" tab="打回时间纠错">
          <div class="corr-pane">
            <div class="corr-toolbar">
              <n-button :loading="loadingRejections" @click="loadRejections">刷新</n-button>
            </div>

            <div v-if="rejectionsError" class="retry-bar" role="alert">
              <span>加载失败：{{ errorText(rejectionsError) }}</span>
              <n-button size="small" @click="loadRejections">重试</n-button>
            </div>

            <div class="table-panel">
            <vxe-table
              ref="correctionsRejectionsTable"
              show-overflow="title"
              :data="rejections"
              :height="rejectionsHeight"
              :empty-text="rejectionsEmpty"
            >
              <vxe-column field="round_no" title="轮次" width="80" />
              <vxe-column field="project_name" title="项目" min-width="210" />
              <vxe-column field="summary" title="打回摘要" min-width="240" />
              <vxe-column field="reason_category" title="原因分类" width="130">
                <template #default="{ row }">{{ row.reason_category || '—' }}</template>
              </vxe-column>
              <vxe-column field="rejected_at" title="打回时间" width="176">
                <template #default="{ row }">
                  <span class="tabular-nums">{{ formatDateTime(row.rejected_at) }}</span>
                </template>
              </vxe-column>
              <vxe-column field="rejected_by_name" title="判定人" width="110">
                <template #default="{ row }">{{ row.rejected_by_name || '—' }}</template>
              </vxe-column>
              <vxe-column title="操作" width="100">
                <template #default="{ row }">
                  <n-button
                    size="small"
                    :aria-label="`纠打回时间 第 ${row.round_no} 轮`"
                    @click="openRejection(row)"
                  >
                    纠时间
                  </n-button>
                </template>
              </vxe-column>
            </vxe-table>
            </div>
          </div>
        </n-tab-pane>
      </n-tabs>
    </template>

    <CorrectFollowUpModal
      v-model:show="followUpModal"
      :target="followUpTarget"
      @corrected="loadFollowUps"
    />
    <CorrectRejectionTimeModal
      v-model:show="rejectionModal"
      :target="rejectionTarget"
      @corrected="loadRejections"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { currentUser } from '../auth.js'
import { errorText } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import CorrectFollowUpModal from '../components/CorrectFollowUpModal.vue'
import CorrectRejectionTimeModal from '../components/CorrectRejectionTimeModal.vue'

const isLead = computed(() => currentUser.value?.role === 'lead')
const meName = computed(() => currentUser.value?.name || '未知')

const route = useRoute()
const router = useRouter()
// Tab 写进 URL：刷新 / 分享 / 后退都能回到同一个纠错视图
const activeTab = computed(() =>
  route.query.tab === 'rejections' ? 'rejections' : 'followups'
)
function setTab(v) {
  if (v === activeTab.value) return
  router.replace({ query: { ...route.query, tab: v } })
}

const followUps = ref([])
const loadingFollowUps = ref(false)
const followUpsError = ref(null)
const followUpModal = ref(false)
const followUpTarget = ref(null)

const rejections = ref([])
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: correctionsFollowUpsTable } = useTableScroll(followUps, 'corrections-followups')
const { tableRef: correctionsRejectionsTable } = useTableScroll(rejections, 'corrections-rejections')
const loadingRejections = ref(false)
const rejectionsError = ref(null)
const rejectionModal = ref(false)
const rejectionTarget = ref(null)

// 表格高度：行少贴合内容，行多封顶 560 内滚
const followUpsHeight = computed(() => tableHeightFor(followUps.value))
const rejectionsHeight = computed(() => tableHeightFor(rejections.value))

const followUpsEmpty = computed(() => {
  if (loadingFollowUps.value) return '加载中…'
  if (followUpsError.value) return '加载失败，请点上方「重试」'
  return '没有可纠的工单。'
})

const rejectionsEmpty = computed(() => {
  if (loadingRejections.value) return '加载中…'
  if (rejectionsError.value) return '加载失败，请点上方「重试」'
  return '没有打回记录。'
})

async function loadFollowUps() {
  loadingFollowUps.value = true
  followUpsError.value = null
  try {
    followUps.value = await api.followUps()
  } catch (e) {
    followUpsError.value = e
  } finally {
    loadingFollowUps.value = false
  }
}

async function loadRejections() {
  loadingRejections.value = true
  rejectionsError.value = null
  try {
    rejections.value = await api.rejections()
  } catch (e) {
    rejectionsError.value = e
  } finally {
    loadingRejections.value = false
  }
}

function openFollowUp(row) {
  followUpTarget.value = row
  followUpModal.value = true
}

function openRejection(row) {
  rejectionTarget.value = row
  rejectionModal.value = true
}

onMounted(() => {
  if (!isLead.value) return
  loadFollowUps()
  loadRejections()
})
</script>

<style scoped>
.corr-pane {
  padding-top: var(--pm-gap-4);
}
.corr-toolbar {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  margin-bottom: var(--pm-gap-12);
}
.corr-toolbar .n-button {
  margin-left: auto;
}
.prio-badge {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: var(--pm-text-micro);
  font-weight: 600;
  line-height: 1;
}
</style>
