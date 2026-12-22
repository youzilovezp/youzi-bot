<template>
  <!-- 概览：板栗看板那种「看板信息」双栏排版（看板名称 / 负责人 / 状态 /
       任务完成率 / 起止时间 + 右侧描述）。
       参考图里被红笔划掉的「主题色」不做。 -->
  <section class="bl-overview" aria-label="看板概览">
    <header class="bl-ov-head">
      <h3 class="bl-ov-name">{{ name }}</h3>
      <span v-if="createdAt" class="bl-ov-sub">创建于 {{ formatDateTime(createdAt) }}</span>
    </header>

    <div class="bl-ov-grid">
      <div class="bl-ov-col">
        <div class="bl-field">
          <span class="bl-label">看板名称</span>
          <span class="bl-value">{{ name }}</span>
        </div>
        <div class="bl-field">
          <span class="bl-label">负责人</span>
          <span class="bl-value" :class="{ 'bl-value--empty': !pmName }">
            {{ pmName || '未指定' }}
          </span>
        </div>
        <div v-if="projectCount != null" class="bl-field">
          <span class="bl-label">看板范围</span>
          <span class="bl-value">全部项目 · {{ projectCount }} 个</span>
        </div>
        <div v-if="stage != null" class="bl-field">
          <span class="bl-label">当前阶段</span>
          <span class="bl-value">{{ stage || '—' }}</span>
        </div>

        <div class="bl-field">
          <span class="bl-label">任务完成率</span>
          <div class="bl-progress">
            <div class="bl-progress-track">
              <div class="bl-progress-fill" :style="{ width: `${rate}%` }"></div>
            </div>
            <span class="bl-progress-num tabular-nums">{{ rate }}%</span>
          </div>
          <span class="bl-hint tabular-nums">
            已关闭 {{ stats.closed }} / 全部 {{ stats.total }} 张工单（已关闭 ÷ 全部工单）
          </span>
        </div>

        <div v-if="startDate != null || endDate != null" class="bl-field">
          <span class="bl-label">起止时间</span>
          <span class="bl-value" :class="{ 'bl-value--empty': !hasRange }">{{ range }}</span>
        </div>
      </div>

      <div class="bl-ov-col">
        <div class="bl-field">
          <span class="bl-label">描述</span>
          <p class="bl-value" :class="{ 'bl-value--empty': !description }">
            {{ description || '还没有描述' }}
          </p>
        </div>

        <div v-if="health" class="bl-field">
          <span class="bl-label">健康度（与项目列表同一口径，现算不落库）</span>
          <div class="bl-stats">
            <div class="bl-stat">
              <div class="bl-stat-label">未关 P0-P1</div>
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

const props = defineProps({
  name: { type: String, default: '' },
  createdAt: { type: String, default: '' },
  pmName: { type: String, default: '' },
  /** null = 跨项目范围，不显示「当前阶段」（不是没数据，是没有这一说） */
  stage: { type: String, default: null },
  /** null = 跨项目范围，不显示「起止时间」 */
  startDate: { type: String, default: null },
  endDate: { type: String, default: null },
  description: { type: String, default: '' },
  /** 全部项目范围时是项目个数，单项目范围时为 null */
  projectCount: { type: Number, default: null },
  /** {open_high_severity, overdue_milestones, stay_days}；缺失时不画这一块 */
  health: { type: Object, default: null },
  /** {total, closed, byStatus: {状态: 数量}} */
  stats: { type: Object, default: () => ({ total: 0, closed: 0, byStatus: {} }) },
})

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
</script>
