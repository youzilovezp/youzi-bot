<template>
  <!-- 「改记录」页：管理员把之前登记错的内容改成对的。

       为什么单独一页而不是把按钮塞进各个列表：
       改记录是管理员的**专项动作**，不是日常操作。
       放在列表里会让「开始处理 / 提交复验」这些高频按钮里混着一个低频高风险
       按钮，容易误点；独立页也天然满足「非管理员看不到入口」。

       页面只对管理员开放（路由守卫 + 后端接口都只有管理员能改）。 -->
  <div>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">改记录</h2>
        <p class="pm-page-sub">
          之前登记错了，可以在这里改成对的：谁负责、严重度、修好和验收的时间、打回时间。
          改完原记录还在，修改原因必须填。
        </p>
      </div>
      <div v-if="isLead" class="pm-page-actions">
        <n-button :loading="loadingFollowUps || loadingRejections" @click="reloadAll">刷新</n-button>
      </div>
    </header>

    <div v-if="!isLead" class="retry-bar" role="alert">
      <span>只有管理员能改记录。当前账号（{{ meName }}）没有这个权限。</span>
    </div>

    <template v-else>
      <n-tabs type="line" animated :value="activeTab" @update:value="setTab">
        <n-tab-pane name="followups" tab="问题记录">
          <div class="corr-pane">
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
              <vxe-column field="title" title="问题" min-width="170" />
              <vxe-column field="project_name" title="项目" min-width="140">
                <template #default="{ row }">{{ row.project_name || '—' }}</template>
              </vxe-column>
              <vxe-column field="assignee_name" title="负责人" width="68">
                <template #default="{ row }">{{ row.assignee_name || '—' }}</template>
              </vxe-column>
              <vxe-column field="responsibility" title="该谁负责" width="88">
                <template #default="{ row }">{{ row.responsibility || '—' }}</template>
              </vxe-column>
              <vxe-column field="severity" title="严重度" width="62">
                <template #default="{ row }">
                  <span
              class="prio-badge"
              :class="`pm-prio--${row.severity || 'P3'}`"
              :title="severityHint(row.severity)"
            >
                    {{ row.severity || '—' }}
                  </span>
                </template>
              </vxe-column>
              <vxe-column field="status" title="状态" width="84">
                <template #default="{ row }">
                  <span class="stage-pill" :class="`stage-pill--${row.status}`">
                    <i class="pm-dot" aria-hidden="true" />
                    {{ row.status }}
                  </span>
                </template>
              </vxe-column>
              <vxe-column field="resolved_at" title="修好的时间" width="148">
                <template #default="{ row }">
                  <span class="tabular-nums">{{ formatDateTime(row.resolved_at) }}</span>
                </template>
              </vxe-column>
              <vxe-column field="verified_at" title="验收通过的时间" width="148">
                <template #default="{ row }">
                  <span class="tabular-nums">{{ formatDateTime(row.verified_at) }}</span>
                </template>
              </vxe-column>
              <vxe-column title="操作" width="88">
                <template #default="{ row }">
                  <n-button
                    size="small"
                    :aria-label="`修改 ${row.title}`"
                    @click="openFollowUp(row)"
                  >
                    改这条
                  </n-button>
                </template>
              </vxe-column>
            </vxe-table>
            </div>
          </div>
        </n-tab-pane>

        <n-tab-pane name="rejections" tab="打回时间">
          <div class="corr-pane">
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
              <vxe-column field="round_no" title="第几轮" width="72" />
              <vxe-column field="project_name" title="项目" min-width="160" />
              <vxe-column field="summary" title="打回原因" min-width="180" />
              <vxe-column field="reason_category" title="问题类型" width="100">
                <template #default="{ row }">{{ row.reason_category || '—' }}</template>
              </vxe-column>
              <vxe-column field="rejected_at" title="打回时间" width="148">
                <template #default="{ row }">
                  <span class="tabular-nums">{{ formatDateTime(row.rejected_at) }}</span>
                </template>
              </vxe-column>
              <vxe-column field="rejected_by_name" title="谁打回的" width="88">
                <template #default="{ row }">{{ row.rejected_by_name || '—' }}</template>
              </vxe-column>
              <vxe-column title="操作" width="96">
                <template #default="{ row }">
                  <n-button
                    size="small"
                    :aria-label="`修改第 ${row.round_no} 轮的打回时间`"
                    @click="openRejection(row)"
                  >
                    改时间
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
import { severityHint } from '../terms.js'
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
  return '没有可以改的问题记录。'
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

function reloadAll() {
  if (!isLead.value) return
  loadFollowUps()
  loadRejections()
}

onMounted(() => {
  if (!isLead.value) return
  loadFollowUps()
  loadRejections()
})
</script>

<style scoped>
.corr-pane {
  padding-top: var(--pm-gap-16);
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
