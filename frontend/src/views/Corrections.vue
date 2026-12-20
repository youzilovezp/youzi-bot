<template>
  <!-- lead 纠错页：集中列出「可以纠的东西」，逐条改。

       为什么单独一页而不是把按钮塞进各个列表：
       纠错是 lead 的**专项动作**（改业绩口径 + 留审计），不是日常操作。
       放在列表里会让「开始处理 / 提交复验」这些高频按钮里混着一个低频高风险
       按钮，容易误点；独立页也天然满足「非 lead 看不到入口」。

       页面只对 lead 开放（路由守卫 + 后端接口都只有 lead 能改）。 -->
  <div>
    <h2 id="page-title">纠错</h2>

    <div v-if="!isLead" class="retry-bar" role="alert">
      <span>纠错是 lead 的专属操作。当前账号（{{ meName }}）不能纠错。</span>
    </div>

    <template v-else>
      <n-tabs type="line" animated style="margin-top: 12px">
        <n-tab-pane name="followups" tab="工单纠错">
          <div style="margin-top: 12px">
            <n-space style="margin-bottom: 10px">
              <n-button :loading="loadingFollowUps" @click="loadFollowUps">刷新</n-button>
            </n-space>

            <div v-if="followUpsError" class="retry-bar" role="alert">
              <span>加载失败：{{ errorText(followUpsError) }}</span>
              <n-button size="small" @click="loadFollowUps">重试</n-button>
            </div>

            <vxe-table
              ref="correctionsFollowUpsTable"
              border
              show-overflow="title"
              :data="followUps"
              height="420"
              :empty-text="followUpsEmpty"
            >
              <vxe-column field="title" title="工单" min-width="220" />
              <vxe-column field="project_name" title="项目" min-width="150">
                <template #default="{ row }">{{ row.project_name || '—' }}</template>
              </vxe-column>
              <vxe-column field="assignee_name" title="负责人" width="110">
                <template #default="{ row }">{{ row.assignee_name || '—' }}</template>
              </vxe-column>
              <vxe-column field="responsibility" title="责任归属" width="100">
                <template #default="{ row }">{{ row.responsibility || '—' }}</template>
              </vxe-column>
              <vxe-column field="severity" title="严重度" width="90" />
              <vxe-column field="status" title="状态" width="100" />
              <vxe-column
                field="resolved_at"
                title="修复时间"
                width="180"
                :formatter="({ cellValue }) => formatDateTime(cellValue)"
              />
              <vxe-column
                field="verified_at"
                title="验证时间"
                width="180"
                :formatter="({ cellValue }) => formatDateTime(cellValue)"
              />
              <vxe-column title="操作" width="110" fixed="right">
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
        </n-tab-pane>

        <n-tab-pane name="rejections" tab="打回时间纠错">
          <div style="margin-top: 12px">
            <n-space style="margin-bottom: 10px">
              <n-button :loading="loadingRejections" @click="loadRejections">刷新</n-button>
            </n-space>

            <div v-if="rejectionsError" class="retry-bar" role="alert">
              <span>加载失败：{{ errorText(rejectionsError) }}</span>
              <n-button size="small" @click="loadRejections">重试</n-button>
            </div>

            <vxe-table
              ref="correctionsRejectionsTable"
              border
              show-overflow="title"
              :data="rejections"
              height="420"
              :empty-text="rejectionsEmpty"
            >
              <vxe-column field="round_no" title="轮次" width="80" />
              <vxe-column field="project_name" title="项目" min-width="180" />
              <vxe-column field="summary" title="打回摘要" min-width="220" />
              <vxe-column field="reason_category" title="原因分类" width="120">
                <template #default="{ row }">{{ row.reason_category || '—' }}</template>
              </vxe-column>
              <vxe-column
                field="rejected_at"
                title="打回时间"
                width="190"
                :formatter="({ cellValue }) => formatDateTime(cellValue)"
              />
              <vxe-column field="rejected_by_name" title="判定人" width="110">
                <template #default="{ row }">{{ row.rejected_by_name || '—' }}</template>
              </vxe-column>
              <vxe-column title="操作" width="110" fixed="right">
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
import api from '../api/index.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { currentUser } from '../auth.js'
import { errorText } from '../feedback.js'
import { formatDateTime } from '../utils/format.js'
import CorrectFollowUpModal from '../components/CorrectFollowUpModal.vue'
import CorrectRejectionTimeModal from '../components/CorrectRejectionTimeModal.vue'

const isLead = computed(() => currentUser.value?.role === 'lead')
const meName = computed(() => currentUser.value?.name || '未知')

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
  loadingRejections.value = false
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
