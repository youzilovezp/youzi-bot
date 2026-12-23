<template>
  <!-- 概览 Tab：阶段 + 健康度 + 里程碑 + 阻塞 + 接手 -->
  <div v-if="data" class="ov-root">
    <div class="ov-lead note">
      项目阶段、健康度、里程碑、阻塞项与研发接手。
    </div>

    <div class="ov-stage">
      <span class="ov-stage-pill" :class="`stage-pill--${data.stage}`">
        <i class="pm-dot" aria-hidden="true" />
        当前阶段：{{ data.stage }}
      </span>
      <span class="note">按验收轮次自动计算：提交验收后进入验收中，打回变返工中，通过后按里程碑完成情况更新</span>
    </div>

    <div class="ov-meta-bar">
      <div class="ov-meta-item">
        <span class="field-label">看板状态（人工表态）</span>
        <n-select
          v-if="canSetStatus"
          size="small"
          class="ov-status-select"
          :value="data.project.board_status"
          :options="boardStatusOptions"
          aria-label="看板状态"
          :disabled="busy === 'boardStatus'"
          @update:value="changeBoardStatus"
        />
        <span v-else class="bl-status" :class="boardStatusClass(data.project.board_status)">
          {{ data.project.board_status || '暂无状态' }}
        </span>
      </div>
      <div class="ov-meta-item">
        <span class="field-label">项目负责人</span>
        <n-select
          v-if="canSetOwner"
          size="small"
          class="ov-owner-select"
          :value="data.project.pm_id"
          :options="ownerOptions"
          aria-label="项目负责人"
          placeholder="默认是你自己"
          filterable
          :disabled="busy === 'owner'"
          @update:value="changeOwner"
        />
        <span v-else class="ov-meta-text">{{ data.project.pm_name || '未指定' }}</span>
      </div>
    </div>

    <!-- 健康度信号：可排序的数值，不用颜色块 -->
    <div class="kpi-strip health-grid">
      <div class="kpi">
        <span class="kpi-label">高优先级问题没关</span>
        <span class="kpi-value health-value" :class="{ 'health-value--danger': data.health.open_high_severity > 0 }">
          {{ data.health.open_high_severity }}
        </span>
        <span class="kpi-sub">未关的 P0 / P1 工单与缺陷</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">逾期里程碑</span>
        <span class="kpi-value health-value" :class="{ 'health-value--warn': data.health.overdue_milestones > 0 }">
          {{ data.health.overdue_milestones }}
        </span>
        <span class="kpi-sub">过了计划日期还没完成</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">停留天数</span>
        <span class="kpi-value health-value">
          {{ data.health.stay_days ?? '—' }}
          <span v-if="isStalled(data.health.stay_days)" class="health-stalled">停滞</span>
        </span>
        <span class="kpi-sub">多久没动了</span>
      </div>
    </div>
    <div class="note ov-stall-note">超过 {{ STALL_DAYS }} 天没写进展、也没提交验收就算「停滞」（写一条进展流水即可刷新）。</div>

    <!-- 里程碑与阻塞项是度量口径的输入，小白第一眼看不出来为什么要填，
         所以默认收起来；summary 上带数量，想看/要加的都还在一手之内。 -->
    <details class="ov-fold" :open="msOpen" @toggle="msOpen = $event.target.open">
      <summary class="ov-fold-head" :aria-expanded="msOpen ? 'true' : 'false'">
        <span class="ov-fold-title">里程碑</span>
        <span class="ov-fold-count tabular-nums">{{ data.milestones.length }}</span>
        <span class="ov-fold-note">过期未完成的计入「逾期里程碑」</span>
      </summary>
      <div class="ov-fold-body">
        <div class="inline-form">
          <div>
            <label class="field-label" for="ms-name">里程碑名</label>
            <n-input
              :input-props="{ id: 'ms-name' }"
              v-model:value="msForm.name"
              placeholder="如：接口联调完成"
              class="ov-ms-name"
              maxlength="200"
            />
          </div>
          <div>
            <span class="field-label">计划日期</span>
            <n-date-picker
              v-model:formatted-value="msForm.planned_at"
              type="date"
              value-format="yyyy-MM-dd"
              placeholder="选择计划日期"
              class="ov-ms-date"
              clearable
              aria-label="里程碑计划日期"
            />
          </div>
          <n-button
            type="primary"
            :loading="busy === 'milestone'"
            :disabled="busy === 'milestone'"
            @click="submitMilestone"
          >
            加里程碑
          </n-button>
      </div>
      <div class="table-panel">
      <vxe-table
        show-overflow="title"
        :data="data.milestones"
        :height="msHeight"
        empty-text="还没有里程碑。填上面的表单加第一个。"
      >
        <vxe-column field="name" title="名称" min-width="180" />
        <vxe-column field="status" title="状态" width="110">
          <template #default="{ row }">
            <span class="stage-pill" :class="`stage-pill--${row.status}`">
              <i class="pm-dot" aria-hidden="true" />
              {{ row.status }}
            </span>
          </template>
        </vxe-column>
        <vxe-column
          field="planned_at"
          title="计划"
          width="130"
          :formatter="({ cellValue }) => formatDate(cellValue)"
        />
        <vxe-column
          field="actual_at"
          title="实际"
          width="130"
          :formatter="({ cellValue }) => formatDate(cellValue)"
        />
        <vxe-column title="操作" width="176">
          <template #default="{ row }">
            <div class="action-cell">
              <template v-if="canMaintain">
                <n-button
                  v-if="row.status === '未开始'"
                  size="small"
                  :disabled="busyId === row.id"
                  @click="moveMilestone(row, '进行中')"
                >
                  开始
                </n-button>
                <template v-else-if="row.status === '进行中'">
                  <n-button
                    size="small"
                    type="primary"
                    :disabled="busyId === row.id"
                    @click="moveMilestone(row, '已完成')"
                  >
                    完成
                  </n-button>
                  <n-button
                    size="small"
                    :disabled="busyId === row.id"
                    @click="moveMilestone(row, '已延期')"
                  >
                    延期
                  </n-button>
                </template>
                <template v-else-if="row.status === '已延期'">
                  <n-button
                    size="small"
                    :disabled="busyId === row.id"
                    @click="moveMilestone(row, '进行中')"
                  >
                    恢复
                  </n-button>
                  <n-button
                    size="small"
                    type="primary"
                    :disabled="busyId === row.id"
                    @click="moveMilestone(row, '已完成')"
                  >
                    完成
                  </n-button>
                </template>
              </template>
              <span v-if="row.status === '已完成'" class="note note--inline">已完成</span>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
      </div>
      </div>
    </details>

    <details class="ov-fold" :open="blkOpen" @toggle="blkOpen = $event.target.open">
      <summary class="ov-fold-head" :aria-expanded="blkOpen ? 'true' : 'false'">
        <span class="ov-fold-title">阻塞项</span>
        <span class="ov-fold-count tabular-nums">{{ openBlockers }}</span>
        <span class="ov-fold-note">尚未解决的阻塞，计入上方统计</span>
      </summary>
      <div class="ov-fold-body">
        <div class="inline-form">
          <div class="ov-blk-title-wrap">
            <label class="field-label" for="blk-title">阻塞描述</label>
            <n-input
              :input-props="{ id: 'blk-title' }"
              v-model:value="blkForm.title"
              placeholder="卡在哪里"
              maxlength="200"
            />
          </div>
          <div>
            <span class="field-label">级别</span>
            <n-select
              aria-label="级别"
              v-model:value="blkForm.level"
              :options="levelOptions"
              class="ov-level-select"
            />
          </div>
          <n-button
            type="primary"
            :loading="busy === 'blocker'"
            :disabled="busy === 'blocker'"
            @click="submitBlocker"
          >
            登记阻塞
          </n-button>
      </div>
      <div class="table-panel">
      <vxe-table
        show-overflow="title"
        :data="data.blockers"
        :height="blkHeight"
        empty-text="没有登记阻塞项。"
      >
        <vxe-column field="title" title="描述" min-width="200" />
        <vxe-column field="level" title="级别" width="80" />
        <vxe-column field="owner_name" title="负责人" width="110" />
        <vxe-column
          field="raised_at"
          title="登记时间"
          width="200"
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column title="操作" width="110">
          <template #default="{ row }">
            <div class="action-cell">
              <n-button
                v-if="!row.cleared_at"
                size="small"
                :disabled="busyId === row.id"
                @click="clearBlocker(row)"
              >
                解除
              </n-button>
              <span v-else class="note note--inline">已解除</span>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
      </div>
      </div>
    </details>


    <h4 class="pm-sub-title">进展流水</h4>
    <p class="note ov-progress-hint">写一条进展会刷新「最近更新」与「停留天数」；进展流水只增不改。</p>
    <div v-if="canMaintain" class="inline-form ov-progress-form">
      <n-input
        :input-props="{ id: 'progress-body' }"
        v-model:value="progressBody"
        placeholder="如：完成接口联调，明天提测"
        maxlength="500"
        class="ov-progress-input"
        @keyup.enter="submitProgress"
      />
      <n-button
        type="primary"
        :loading="busy === 'progress'"
        :disabled="busy === 'progress'"
        @click="submitProgress"
      >
        记一条进展
      </n-button>
    </div>
    <ul v-if="progressRows.length" class="ov-progress-list">
      <li v-for="p in progressRows" :key="p.id" class="ov-progress-row">
        <span class="ov-progress-meta">{{ p.author_name || '成员' }} · {{ formatDateTime(p.created_at) }}</span>
        <span class="ov-progress-body">{{ p.body }}</span>
      </li>
    </ul>
    <p v-else class="note ov-progress-empty">还没有进展记录。</p>

    <h4 class="pm-sub-title">谁在负责</h4>
    <div class="inline-form">
      <div>
        <span class="field-label field-label--required">选人</span>
        <n-select
          aria-label="研发"
          v-model:value="asgForm.dev_id"
          :options="devOptions"
          placeholder="选研发"
          class="ov-dev-select"
        />
      </div>
      <div>
        <span class="field-label">担任角色</span>
        <n-select
          aria-label="角色"
          v-model:value="asgForm.role"
          :options="roleOptions"
          class="ov-role-select"
        />
      </div>
      <n-button
        type="primary"
        :loading="busy === 'assignment'"
        :disabled="busy === 'assignment'"
        @click="submitAssignment"
      >
        指派
      </n-button>
    </div>
    <div class="table-panel">
    <vxe-table
      show-overflow="title"
      :data="data.assignments"
      :height="asgHeight"
      empty-text="还没有指派。选一个人点「指派」，接手后他才能提交验收。"
    >
      <vxe-column field="dev_name" title="研发" width="120" />
      <vxe-column field="role" title="担任" width="90" />
      <vxe-column
        field="assigned_at"
        title="接手时间"
        min-width="180"
        :formatter="({ cellValue }) => formatDateTime(cellValue)"
      />
      <vxe-column
        field="ended_at"
        title="结束时间"
        min-width="180"
        :formatter="({ cellValue }) => formatDateTime(cellValue)"
      />
      <vxe-column title="操作" width="190">
        <template #default="{ row }">
          <div class="action-cell">
            <n-button
              v-if="row.in_hand && canSubmit(row)"
              size="small"
              type="primary"
              :disabled="busyId === row.id"
              @click="submitAcceptance(row)"
            >
              提交验收
            </n-button>
            <n-button
              v-if="row.in_hand"
              size="small"
              :disabled="busyId === row.id"
              @click="endAsg(row)"
            >
              结束
            </n-button>
            <span v-else class="note note--inline">已交接</span>
          </div>
        </template>
      </vxe-column>
    </vxe-table>
    </div>
  </div>

  <!-- 失败：保留上一次数据 + 可重试入口（原来是 alert 后界面不动） -->
  <div v-else-if="loadError" class="error-banner" role="alert">
    <span>概览加载失败：{{ errorText(loadError) }}</span>
    <n-button size="small" @click="load">重试</n-button>
  </div>
  <div v-else class="pm-card note" role="status">正在加载项目概览…</div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../../api/index.js'
import { currentUser } from '../../auth.js'
import { errorText, notify } from '../../feedback.js'
import { formatDate, formatDateTime } from '../../utils/format.js'
import { isStalled, STALL_DAYS } from '../../utils/health.js'
import { tableHeightFor } from '../../utils/tableHeight.js'
import { BOARD_STATUSES, boardStatusClass } from '../../boardStatus.js'

const props = defineProps({ projectId: { type: String, required: true } })
const emit = defineEmits(['changed'])

const data = ref(null)
/** 还没解除的阻塞项数（summary 上的数字，已解除的不算） */
const openBlockers = computed(
  () => (data.value?.blockers || []).filter((b) => !b.cleared_at).length
)
// 表格高度：行少贴合内容，行多封顶 560 内滚
const msHeight = computed(() => tableHeightFor(data.value?.milestones))
const blkHeight = computed(() => tableHeightFor(data.value?.blockers))
const asgHeight = computed(() => tableHeightFor(data.value?.assignments))
const loadError = ref(null)
const devOptions = ref([])
const levelOptions = ['高', '中', '低'].map((v) => ({ label: v, value: v }))
const roleOptions = ['主责', '协作'].map((v) => ({ label: v, value: v }))

const msForm = reactive({ name: '', planned_at: null })
const blkForm = reactive({ title: '', level: '中' })
const asgForm = reactive({ dev_id: null, role: '主责' })
const progressBody = ref('')
const progressRows = ref([])
const userOptionsAll = ref([])
// 里程碑是健康度（逾期数）的直接输入，默认展开，让人一眼看到去哪维护
const msOpen = ref(true)
const blkOpen = ref(false)

const boardStatusOptions = BOARD_STATUSES.map((s) => ({ label: s, value: s }))
const canMaintain = computed(() => {
  const perms = data.value?.permissions
  if (perms && typeof perms.can_maintain === 'boolean') return perms.can_maintain
  const u = currentUser.value
  if (!u) return false
  const uid = u.user_id || u.id
  return u.role === 'lead' || data.value?.project?.pm_id === uid
})
const canSetStatus = computed(() => Boolean(data.value?.permissions?.can_set_status))
const canSetOwner = computed(() => Boolean(data.value?.permissions?.can_set_owner))
const ownerOptions = computed(() => {
  const opts = userOptionsAll.value.map((u) => ({ label: u.name, value: u.id }))
  const p = data.value?.project
  if (p?.pm_id && !opts.some((o) => o.value === p.pm_id)) {
    opts.unshift({ label: p.pm_name || p.pm_id, value: p.pm_id })
  }
  return opts
})

/** 正在进行的写操作（按钮防重入：'milestone' | 'blocker' | 'assignment'） */
const busy = ref(null)
/** 正在处理的行 id（行内操作防重入） */
const busyId = ref(null)

let seq = 0
async function load() {
  const mine = ++seq
  try {
    const [res, progress] = await Promise.all([
      api.projectOverview(props.projectId),
      api.projectProgress(props.projectId).catch(() => []),
    ])
    if (mine !== seq) return
    data.value = res
    progressRows.value = Array.isArray(progress) ? progress : []
    loadError.value = null
  } catch (e) {
    if (mine !== seq) return
    loadError.value = e
    notify.error(e)
  }
}

async function loadUsers() {
  try {
    userOptionsAll.value = await api.users()
  } catch (e) {
    console.warn('成员候选加载失败', e)
  }
}

async function changeBoardStatus(status) {
  if (!status || status === data.value?.project?.board_status) return
  await runWrite(
    'boardStatus',
    () => api.setBoardStatus(props.projectId, status),
    `看板状态已改为「${status}」`
  )
  emit('changed')
}

async function changeOwner(uid) {
  if (uid === data.value?.project?.pm_id) return
  await runWrite(
    'owner',
    () => api.setBoardOwner(props.projectId, uid || null),
    '负责人已更新'
  )
  emit('changed')
}

async function submitProgress() {
  const text = progressBody.value.trim()
  if (!text) {
    notify.warning('先写点进展内容')
    return
  }
  await runWrite(
    'progress',
    async () => {
      await api.addProgress(props.projectId, { body: text })
      progressBody.value = ''
    },
    '进展已记录'
  )
  emit('changed')
}

async function loadDevs() {
  try {
    devOptions.value = (await api.users('dev')).map((u) => ({
      label: u.name,
      value: u.id,
    }))
  } catch (e) {
    // 下拉候选拉不到不影响看概览
    console.warn('研发候选加载失败', e)
  }
}

/** 写操作的统一外壳：防重入 + 成功提示 + 失败提示 */
async function runWrite(kind, fn, successMessage) {
  if (busy.value || busyId.value) return
  busy.value = kind
  try {
    await fn()
    notify.success(successMessage)
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    busy.value = null
  }
}

async function runRowWrite(row, fn, successMessage) {
  if (busy.value || busyId.value) return
  busyId.value = row.id
  try {
    await fn()
    notify.success(successMessage)
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    busyId.value = null
  }
}

async function submitMilestone() {
  if (!msForm.name.trim()) {
    notify.warning('里程碑名不能为空')
    return
  }
  await runWrite(
    'milestone',
    async () => {
      const rawDate = msForm.planned_at
      const plannedAt =
        typeof rawDate === 'number'
          ? new Date(rawDate).toISOString().slice(0, 10)
          : rawDate || null
      await api.addMilestone(props.projectId, {
        name: msForm.name.trim(),
        planned_at: plannedAt,
      })
      msForm.name = ''
      msForm.planned_at = null
    },
    '里程碑已添加'
  )
}

async function moveMilestone(row, target) {
  await runRowWrite(
    row,
    () => api.milestone(row.id, target),
    `里程碑已更新为「${target}」`
  )
  emit('changed')
}

async function submitBlocker() {
  if (!blkForm.title.trim()) {
    notify.warning('阻塞描述不能为空')
    return
  }
  await runWrite(
    'blocker',
    async () => {
      await api.addBlocker(props.projectId, {
        title: blkForm.title.trim(),
        level: blkForm.level,
      })
      blkForm.title = ''
    },
    '阻塞项已登记'
  )
}

async function clearBlocker(row) {
  await runRowWrite(row, () => api.clearBlocker(row.id), '阻塞项已解除')
}

async function submitAssignment() {
  if (!asgForm.dev_id) {
    notify.warning('先选一个研发')
    return
  }
  await runWrite(
    'assignment',
    async () => {
      await api.assignDev(props.projectId, {
        dev_id: asgForm.dev_id,
        role: asgForm.role,
      })
      asgForm.dev_id = null
    },
    '已指派'
  )
}

async function endAsg(row) {
  await runRowWrite(row, () => api.endAssignment(row.id), '接手已结束')
}

/** 谁能提交验收：与后端 assert_can_submit 一致（本项目研发 / 本项目 PM / 管理员） */
function canSubmit(row) {
  const u = currentUser.value
  if (!u || !row.in_hand) return false
  const role = u.role
  const uid = u.user_id || u.id
  if (role === 'lead') return true
  if (role === 'pm') return data.value?.project?.pm_id === uid
  if (role === 'dev') return row.dev_id === uid
  return false
}

/** 取最新一份需求文档的版本号，随这一轮一起记下来 */
async function latestDocVersion() {
  try {
    const docs = await api.projectDocs(props.projectId)
    const row = docs.find((d) => d.version)
    return row?.version || null
  } catch {
    // 文档版本只是快照，拉不到不挡提交
    return null
  }
}

async function submitAcceptance(row) {
  if (busy.value || busyId.value) return
  const docVersion = await latestDocVersion()
  busyId.value = row.id
  try {
    const res = await api.submitAcceptance({
      project_id: props.projectId,
      assignment_id: row.id,
      doc_version: docVersion,
    })
    notify.success(`已提交第 ${res.round_no} 轮验收，等验收人判结论`)
    await load()
    emit('changed')
  } catch (e) {
    notify.error(e)
  } finally {
    busyId.value = null
  }
}

watch(
  () => props.projectId,
  () => {
    data.value = null
    progressRows.value = []
    load()
    loadDevs()
    loadUsers()
  },
  { immediate: true }
)

defineExpose({ load })
</script>

<style scoped>
.ov-stage {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
  margin-bottom: var(--pm-gap-16);
}
.ov-stage .note {
  margin: 0;
}
.ov-stage-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 30px;
  padding: 0 12px;
  border-radius: 999px;
  font-size: var(--pm-text-body);
  font-weight: 600;
  line-height: 1;
}
.ov-stage-pill .pm-dot {
  width: 7px;
  height: 7px;
  background: currentColor;
}
.health-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-bottom: var(--pm-gap-8);
}
.health-value {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
  font-size: var(--pm-text-page-lg);
  line-height: 1.2;
}
.health-value--danger {
  color: var(--pm-danger-strong);
}
.health-value--warn {
  color: var(--pm-tag-warning-fg);
}
.health-stalled {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border-radius: 999px;
  background: var(--pm-tag-warning-bg);
  font-size: var(--pm-text-micro);
  font-weight: 600;
  color: var(--pm-tag-warning-fg);
}
.ov-stall-note {
  margin-bottom: var(--pm-gap-20);
}
.ov-lead {
  margin: 0 0 var(--pm-gap-16);
  max-width: 68ch;
  line-height: 1.7;
}
/* 里程碑 / 阻塞项：默认收起的一行，展开后才是一整块表单与表格 */
.ov-fold {
  margin-top: var(--pm-gap-16);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
  background: var(--pm-ground);
  padding: 0 var(--pm-gap-14);
}
.ov-fold-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
  padding: var(--pm-gap-12) 0;
  cursor: pointer;
  list-style: none;
}
.ov-fold-head::-webkit-details-marker {
  display: none;
}
.ov-fold-head::before {
  content: '▸';
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-faint);
  transition: transform 0.15s ease;
}
.ov-fold[open] .ov-fold-head::before {
  transform: rotate(90deg);
}
.ov-fold-head:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
  border-radius: 4px;
}
.ov-fold-title {
  font-size: var(--pm-text-title);
  font-weight: 600;
}
.ov-fold-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--pm-tag-default-bg);
  font-size: var(--pm-text-micro);
  font-weight: 600;
  color: var(--pm-ink-soft);
}
.ov-fold-note {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-faint);
}
.ov-fold-body {
  padding-bottom: var(--pm-gap-8);
}
.pm-sub-title {
  margin: var(--pm-gap-24) 0 var(--pm-gap-10);
  padding-top: var(--pm-gap-4);
  font-size: var(--pm-text-title);
  font-weight: 600;
  letter-spacing: -0.01em;
}
@media (max-width: 760px) {
  .health-grid {
    grid-template-columns: 1fr;
  }
}
.ov-root { min-width: 0; }
.ov-ms-name { width: 14rem; max-width: 100%; }
.ov-status-select { width: 10.5rem; }
.ov-owner-select { width: 12rem; }
.ov-meta-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-24);
  padding: var(--pm-gap-12) var(--pm-gap-14);
  margin-bottom: var(--pm-gap-16);
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius-lg);
  background: var(--pm-ground);
}
.ov-meta-item {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
}
.ov-meta-item .field-label {
  margin: 0;
  white-space: nowrap;
}
.ov-meta-text {
  font-weight: 500;
}
.ov-progress-hint {
  margin: 0 0 var(--pm-gap-8);
}
.ov-progress-form {
  margin-bottom: var(--pm-gap-10);
}
.ov-progress-input {
  flex: 1;
  min-width: 16rem;
}
.ov-progress-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-6, 6px);
}
.ov-progress-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--pm-gap-12);
  padding: 8px 12px;
  border: 1px solid var(--pm-line);
  border-radius: var(--pm-radius);
  background: var(--pm-ground);
}
.ov-progress-meta {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
  white-space: nowrap;
}
.ov-progress-empty {
  margin: 0;
}
.ov-ms-date { width: 11rem; max-width: 100%; }
.ov-blk-title-wrap { flex: 1; min-width: 14rem; }
.ov-level-select { width: 6.5rem; }
.ov-dev-select { width: 11rem; max-width: 100%; }
.ov-role-select { width: 7rem; }
.note--inline { margin: 0; }
.ov-fold-body { min-width: 0; }
</style>
