<template>
  <!-- 概览：板栗看板那种「看板设置」双栏排版，字段归属改成了我们的层级：
       空间 → 项目 → 工单。这里展示的是项目（不是「看板」）——
       `Board.vue` 灌进来的是 p.name / p.space_name / p.pm_id / 项目动态，
       所以标题一律叫「项目」；上一轮已把空间页的「看板」改成「项目」，不能在这里回退。
       左栏：项目名称 / 所属空间 / 状态 / 负责人（+ 添加）/ 起止时间 / 任务完成率。
       右栏：描述 / 项目动态 / 健康度 / 工单分布。
       参考图里被红笔划掉的「主题色」「进度目标」「关联目标」不做 ——
       那些是板栗的目标板块概念，本仓库的口径是工单，不另造一套目标。 -->
  <section class="bl-overview" aria-label="项目概览">
    <header class="bl-ov-head">
      <h3 class="bl-ov-name">{{ name }}</h3>
      <span v-if="createdAt" class="bl-ov-sub">创建于 {{ formatDateTime(createdAt) }}</span>
    </header>

    <div class="bl-ov-grid">
      <div class="bl-ov-col">
        <div class="bl-field">
          <span class="bl-label">项目名称</span>
          <span class="bl-value">{{ name }}</span>
        </div>

        <div class="bl-field">
          <span class="bl-label">所属空间</span>
          <span class="bl-value" :class="{ 'bl-value--empty': !spaceName }">
            {{ spaceName || '未归属空间' }}
          </span>
          <span v-if="spaceCreatorName" class="bl-hint">
            空间创建者：{{ spaceCreatorName }}（可关联项目负责人）
          </span>
        </div>

        <div class="bl-field">
          <span class="bl-label" id="bl-status-label">看板状态</span>
          <!-- 四档手工表态：暂无状态 / 正常进度 / 存在风险 / 偏离进度。
               它**不是**项目阶段（阶段由轮次派生、不可手写），两者互不覆盖。 -->
          <div class="bl-inline-ctl">
            <select
              v-if="canSetStatus"
              class="bl-status-select"
              :class="statusClass"
              :value="boardStatus"
              :disabled="statusSaving"
              aria-labelledby="bl-status-label"
              @change="$emit('set-status', $event.target.value)"
            >
              <option v-for="s in BOARD_STATUSES" :key="s" :value="s">{{ s }}</option>
            </select>
            <span v-else class="bl-status" :class="statusClass">{{ boardStatus }}</span>
          </div>
          <span v-if="canSetStatus" class="bl-hint">人工表态，与下方按验收自动算出的「当前阶段」分开记</span>
        </div>

        <div class="bl-field">
          <span class="bl-label">负责人</span>
          <div class="bl-owner">
            <span v-if="pmName" class="bl-owner-face" aria-hidden="true">{{ pmName.slice(0, 1) }}</span>
            <span class="bl-value" :class="{ 'bl-value--empty': !pmName }">
              {{ pmName || '未指定' }}
            </span>
            <n-popselect
              v-if="canSetOwner"
              :value="pmId || null"
              :options="ownerOptions"
              trigger="click"
              placement="bottom-start"
              :width="220"
              scrollable
              @update:value="$emit('set-owner', $event)"
            >
              <button
                type="button"
                class="bl-tool-btn bl-owner-add"
                :disabled="ownerSaving"
                :aria-label="`关联项目负责人（当前：${pmName || '未指定'}）`"
              >
                ＋ {{ pmName ? '更换' : '添加' }}
              </button>
            </n-popselect>
          </div>
          <span v-if="!canSetOwner" class="bl-hint">由管理员或空间创建者关联</span>
        </div>

        <div v-if="stage" class="bl-field">
          <span class="bl-label">当前阶段</span>
          <span class="bl-value">
            <span class="stage-pill" :class="`stage-pill--${stage}`">
              <i class="pm-dot" aria-hidden="true" />
              {{ stage }}
            </span>
          </span>
        </div>

        <div v-if="startDate != null || endDate != null" class="bl-field">
          <span class="bl-label">起止时间</span>
          <span class="bl-value" :class="{ 'bl-value--empty': !hasRange }">
            {{ hasRange ? range : '未设置起止时间' }}
          </span>
        </div>

        <div class="bl-field">
          <span class="bl-label" id="bl-rate-label">任务完成率</span>
          <div class="bl-progress">
            <div
              class="bl-progress-track"
              role="progressbar"
              aria-labelledby="bl-rate-label"
              :aria-valuenow="rate"
              aria-valuemin="0"
              aria-valuemax="100"
            >
              <div class="bl-progress-fill" :style="{ width: `${rate}%` }"></div>
            </div>
            <span class="bl-progress-num tabular-nums">{{ rate }}%</span>
          </div>
          <span class="bl-hint tabular-nums">
            已关闭 {{ stats.closed }} / 全部 {{ stats.total }} 张工单
          </span>
        </div>
      </div>

      <div class="bl-ov-col">
        <div class="bl-field">
          <span class="bl-label">描述</span>
          <p class="bl-value" :class="{ 'bl-value--empty': !description }">
            {{ description || '还没有项目描述（在项目资料里补充）' }}
          </p>
        </div>

        <div class="bl-field">
          <div class="bl-activity-head">
            <span class="bl-label">项目动态</span>
            <span v-if="activity && activity.length" class="bl-hint">项目设置与旗下工单的关键改动</span>
          </div>
          <ol v-if="activity && activity.length" class="bl-activity">
            <li v-for="a in activity" :key="a.id" class="bl-activity-row">
              <div class="bl-activity-main">
                <span v-if="a.target_code" class="bl-activity-tag" :title="a.target_title || ''">{{ a.target_code }}</span>
                <span v-else class="bl-activity-tag bl-activity-tag--project">项目</span>
                <span class="bl-activity-body">{{ a.body || a.text }}</span>
              </div>
              <div class="bl-activity-sub">
                <span class="bl-activity-actor">{{ a.actor_name }}</span>
                <span class="bl-activity-dot" aria-hidden="true">·</span>
                <time class="bl-activity-time tabular-nums" :datetime="a.at" :title="formatDateTime(a.at)">{{ shortTime(a.at) }}</time>
              </div>
            </li>
          </ol>
          <p v-else class="bl-hint">这个项目还没有改动记录。</p>
        </div>

        <div v-if="health" class="bl-field">
          <span class="bl-label">健康度</span>
          <div class="bl-stats">
            <div class="bl-stat">
              <div class="bl-stat-label">未关高优问题</div>
              <div
                class="bl-stat-value tabular-nums"
                :class="{ 'bl-stat-value--danger': health.open_high_severity > 0 }"
              >
                {{ health.open_high_severity }}
              </div>
            </div>
            <div class="bl-stat">
              <div class="bl-stat-label">逾期里程碑</div>
              <div
                class="bl-stat-value tabular-nums"
                :class="{ 'bl-stat-value--danger': health.overdue_milestones > 0 }"
              >
                {{ health.overdue_milestones }}
              </div>
            </div>
            <div class="bl-stat">
              <div class="bl-stat-label">停留天数</div>
              <div class="bl-stat-value tabular-nums">
                {{ health.stay_days == null ? '—' : health.stay_days }}
              </div>
            </div>
          </div>
          <span class="bl-hint">P0/P1 未关工单 + P0/P1 未关缺陷；与项目列表同一计算方式</span>
        </div>

        <div class="bl-field">
          <span class="bl-label">工单分布</span>
          <div class="bl-dist">
            <div v-for="d in dist" :key="d.key" class="bl-dist-row">
              <span>{{ d.key }}</span>
              <div class="bl-dist-bar">
                <div class="bl-dist-fill" :style="{ width: `${d.pct}%` }"></div>
              </div>
              <span class="tabular-nums">{{ d.count }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { formatDate, formatDateTime } from '../../utils/format.js'
import { FOLLOW_UP_STATUSES } from '../../followUpState.js'
import { BOARD_STATUSES, boardStatusClass } from '../../boardStatus.js'

const props = defineProps({
  name: { type: String, default: '' },
  createdAt: { type: String, default: '' },
  pmId: { type: String, default: null },
  pmName: { type: String, default: '' },
  /** 所属空间（板栗里叫团队；界面字段原叫「所属团队及分组」，按要求改名） */
  spaceName: { type: String, default: '' },
  spaceCreatorName: { type: String, default: '' },
  boardStatus: { type: String, default: BOARD_STATUSES[0] },
  canSetOwner: { type: Boolean, default: false },
  canSetStatus: { type: Boolean, default: false },
  /** 关联负责人时候选人： [{id, name}] */
  users: { type: Array, default: () => [] },
  /** 看板动态（项目的改动流水）：[{id, at, text}] */
  activity: { type: Array, default: () => [] },
  /** null = 跨项目范围，不显示「起止时间」 */
  startDate: { type: String, default: null },
  endDate: { type: String, default: null },
  description: { type: String, default: '' },
  /** {open_high_severity, overdue_milestones, stay_days}；缺失时不画这一块 */
  health: { type: Object, default: null },
  /** {total, closed, byStatus: {状态: 数量}} */
  stats: { type: Object, default: () => ({ total: 0, closed: 0, byStatus: {} }) },
  /** 单项目派生阶段（全部项目范围为空串，不显示这一栏） */
  stage: { type: String, default: '' },
  /** 状态 / 负责人保存中：禁用控件防连点 */
  statusSaving: { type: Boolean, default: false },
  ownerSaving: { type: Boolean, default: false },
})

defineEmits(['set-owner', 'set-status'])

const hasRange = computed(() => Boolean(props.startDate || props.endDate))

const range = computed(() => {
  if (!hasRange.value) return '未设置起止时间'
  const s = props.startDate ? formatDate(props.startDate) : '未定'
  const e = props.endDate ? formatDate(props.endDate) : '未定'
  return `${s} ~ ${e}`
})

const rate = computed(() => {
  const { total, closed } = props.stats
  if (!total) return 0
  return Math.round((closed / total) * 100)
})

const dist = computed(() => {
  const total = props.stats.total || 0
  return FOLLOW_UP_STATUSES.map((s) => {
    const count = props.stats.byStatus?.[s] || 0
    return { key: s, count, pct: total ? Math.round((count / total) * 100) : 0 }
  })
})

const statusClass = computed(() => boardStatusClass(props.boardStatus))

const ownerOptions = computed(() =>
  props.users.map((u) => ({ label: u.name, value: u.id }))
)

function shortTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
</script>
