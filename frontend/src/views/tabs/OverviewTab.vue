<template>
  <!-- 概览 Tab：看板状态 + 健康度 + 里程碑 + 阻塞 + 接手 -->
  <div v-if="data" class="ov-root">
    <p class="yz-note ov-lead">
      项目健康度、里程碑、阻塞项与研发接手；看板状态在上方维护。
    </p>

    <div class="ov-meta-bar">
      <div class="ov-meta-item">
        <span class="yz-field-label">看板状态（人工表态）</span>
        <div v-if="canSetStatus" class="ov-status-select">
          <YzSelect
            aria-label="看板状态"
            :model-value="data.project.board_status"
            :options="boardStatusOptions"
            :disabled="busy === 'boardStatus'"
            @update:model-value="changeBoardStatus"
          />
        </div>
        <BoardStatusPill v-else :status="data.project.board_status" />
      </div>
      <div class="ov-meta-item">
        <span class="yz-field-label">项目负责人</span>
        <div v-if="canSetOwner" class="ov-owner-select">
          <YzSelect
            aria-label="项目负责人"
            :model-value="data.project.pm_id"
            :options="ownerOptions"
            placeholder="默认是你自己"
            filterable
            :disabled="busy === 'owner'"
            @update:model-value="changeOwner"
          />
        </div>
        <span v-else class="ov-meta-text">{{ data.project.pm_name || '未指定' }}</span>
      </div>
    </div>

    <!-- 健康度信号：可排序的数值，不用颜色块 -->
    <div class="yz-kpi-strip health-grid">
      <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
        <span class="yz-kpi__label">高优先级问题没关</span>
        <span
          class="yz-kpi__value"
          :class="{ 'yz-kpi__value--danger': data.health.open_high_severity > 0 }"
        >
          {{ data.health.open_high_severity }}
        </span>
        <span class="yz-kpi__sub">未关的 P0 / P1 工单与缺陷</span>
      </div>
      <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
        <span class="yz-kpi__label">逾期里程碑</span>
        <span
          class="yz-kpi__value"
          :class="{ 'yz-kpi__value--warn': data.health.overdue_milestones > 0 }"
        >
          {{ data.health.overdue_milestones }}
        </span>
        <span class="yz-kpi__sub">过了计划日期还没完成</span>
      </div>
      <div class="yz-kpi yz-spotlight yz-glow-edge" @pointermove="onSpotlight">
        <span class="yz-kpi__label">停留天数</span>
        <span class="yz-kpi__value">
          {{ data.health.stay_days ?? '—' }}
          <span v-if="isStalled(data.health.stay_days)" class="ov-stalled">停滞</span>
        </span>
        <span class="yz-kpi__sub">多久没动了</span>
      </div>
    </div>

    <!-- 里程碑与阻塞项是度量口径的输入，小白第一眼看不出来为什么要填，
         所以默认收起来（里程碑例外：它直接决定「逾期里程碑」这个数）；
         summary 上带数量，想看/要加的都还在一手之内。 -->
    <MilestoneFold
      :milestones="data.milestones"
      :can-maintain="canMaintain"
      :busy="busy"
      :busy-id="busyId"
      @add="submitMilestone"
      @move="moveMilestone"
    />

    <BlockerFold
      :blockers="data.blockers"
      :busy="busy"
      :busy-id="busyId"
      @add="submitBlocker"
      @clear="clearBlocker"
    />

    <AssignmentPanel
      :assignments="data.assignments"
      :dev-options="devOptions"
      :busy="busy"
      :busy-id="busyId"
      @add="submitAssignment"
      @end="endAsg"
      @submit-acceptance="submitAcceptance"
    />

    <!-- 项目级成员：谁在这个项目里、是什么身份（权限随项目走的落地界面） -->
    <ProjectMembers :project-id="projectId" :project-name="data.project?.name" />
  </div>

  <!-- 失败：保留上一次数据 + 可重试入口（原来是 alert 后界面不动） -->
  <div v-else-if="loadError" class="yz-banner yz-banner--error" role="alert">
    <span>概览加载失败：{{ errorText(loadError) }}</span>
    <YzButton size="sm" @click="load">重试</YzButton>
  </div>
  <div v-else class="yz-note ov-loading" role="status">正在加载项目概览…</div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '../../api/index.js'
import { currentUser } from '../../auth.js'
import { useSpotlight } from '../../composables/useSpotlight.js'
import { errorText, notify } from '../../feedback.js'
import { isStalled } from '../../utils/health.js'
import { BOARD_STATUSES } from '../../boardStatus.js'
import ProjectMembers from '../../components/ProjectMembers.vue'
import AssignmentPanel from '../projects/AssignmentPanel.vue'
import BlockerFold from '../projects/BlockerFold.vue'
import BoardStatusPill from '../projects/BoardStatusPill.vue'
import MilestoneFold from '../projects/MilestoneFold.vue'
import YzButton from '../../components/ui/YzButton.vue'
import YzSelect from '../../components/ui/YzSelect.vue'

const props = defineProps({ projectId: { type: String, required: true } })
const emit = defineEmits(['changed'])

/** KPI 卡的聚光与描边辉光：指针位置写 CSS 变量，样式在 app.css */
const { onPointerMove: onSpotlight } = useSpotlight()

const data = ref(null)
const loadError = ref(null)
const devOptions = ref([])
const userOptionsAll = ref([])

const boardStatusOptions = BOARD_STATUSES.map((s) => ({ label: s, value: s }))
const canMaintain = computed(() => {
  const perms = data.value?.permissions
  if (perms && typeof perms.can_maintain === 'boolean') return perms.can_maintain
  const u = currentUser.value
  if (!u) return false
  const uid = u.user_id || u.id
  return u.role === 'admin' || data.value?.project?.pm_id === uid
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
    const res = await api.projectOverview(props.projectId)
    if (mine !== seq) return
    data.value = res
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

/** 子组件把「填好的表单 + 清空回调」交回来：写成功后由这里清空 */
async function submitMilestone(payload) {
  await runWrite(
    'milestone',
    async () => {
      await api.addMilestone(props.projectId, {
        name: payload.name,
        planned_at: payload.planned_at,
      })
      payload.done()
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

async function submitBlocker(payload) {
  await runWrite(
    'blocker',
    async () => {
      await api.addBlocker(props.projectId, {
        title: payload.title,
        level: payload.level,
      })
      payload.done()
    },
    '阻塞项已登记'
  )
}

async function clearBlocker(row) {
  await runRowWrite(row, () => api.clearBlocker(row.id), '阻塞项已解除')
}

async function submitAssignment(payload) {
  await runWrite(
    'assignment',
    async () => {
      await api.assignDev(props.projectId, {
        dev_id: payload.dev_id,
        role: payload.role,
      })
      payload.done()
    },
    '已指派'
  )
}

async function endAsg(row) {
  await runRowWrite(row, () => api.endAssignment(row.id), '接手已结束')
}

/**
 * 谁能提交验收：**后端算好了**（overview 接口每行带 can_submit）。
 *
 * 为什么不由前端自己判：前端曾按**全局** role 判，而后端按**项目级**角色判
 * （权限随项目走）——两边规则不一样，前端就会给一个点了必定 403 的按钮。
 * 规则只有一份，在后端；前端只照着显示（按钮的出现条件在 AssignmentPanel）。
 */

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
    load()
    loadDevs()
    loadUsers()
  },
  { immediate: true }
)

defineExpose({ load })
</script>

<style scoped>
.ov-root {
  min-width: 0;
}
.ov-lead {
  margin: 0 0 1rem;
  max-width: 68ch;
  line-height: 1.7;
}
.ov-meta-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 1.5rem;
  padding: 0.75rem 0.875rem;
  margin-bottom: 1rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-control);
  background: var(--yz-card);
}
.ov-meta-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
.ov-meta-item .yz-field-label {
  margin: 0;
  white-space: nowrap;
}
.ov-meta-text {
  font-weight: 500;
}
.ov-status-select {
  width: 10.5rem;
}
.ov-owner-select {
  width: 12rem;
}

.yz-kpi-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 0.5rem;
}
@media (max-width: 760px) {
  .yz-kpi-strip {
    grid-template-columns: minmax(0, 1fr);
  }
}
/* 数值卡：只有数字变色，不铺色块（Bold 方向的状态色规则） */
.yz-kpi__value--danger {
  color: var(--yz-danger-strong);
}
.yz-kpi__value--warn {
  color: var(--yz-pill-pending-fg);
}
.ov-stalled {
  display: inline-flex;
  align-items: center;
  height: 1.25rem;
  margin-left: 0.5rem;
  padding: 0 0.4375rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-pill-pending-bg);
  font-size: var(--yz-text-micro);
  font-weight: 600;
  vertical-align: middle;
  color: var(--yz-pill-pending-fg);
}
.ov-loading {
  margin: 0;
  padding: 1rem 0;
}
</style>
