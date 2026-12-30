<template>
  <!--
    工单详情弹窗的字段区（属性面板）。

    抽出来是因为主弹窗同时要管：时间线拉取、状态流转、纠错链、三个子弹窗。
    字段区是纯展示 + 一个截止日期写入口，单独放一份，主弹窗才读得完。
  -->
  <dl class="fu-fields">
    <div class="fu-field">
      <dt>来源</dt>
      <dd>{{ item?.source || '—' }}</dd>
    </div>
    <div class="fu-field">
      <dt>严重度</dt>
      <dd>
        <span
          class="yz-pill"
          :class="`yz-pill--${item?.severity || 'P3'}`"
          :title="severityHint(item?.severity)"
        >
          {{ item?.severity || '—' }}
        </span>
      </dd>
    </div>
    <div class="fu-field">
      <dt>责任归属</dt>
      <dd>{{ item?.responsibility || '—' }}</dd>
    </div>
    <div class="fu-field">
      <dt>负责人</dt>
      <dd>{{ item?.assignee_name || '未指派' }}</dd>
    </div>
    <div class="fu-field">
      <dt>所属项目</dt>
      <dd>{{ projectName || item?.project_name || item?.project_id || '—' }}</dd>
    </div>
    <!-- 所属需求：卡片是需求下的任务，关联到需求（requirement_id） -->
    <div class="fu-field">
      <dt>所属需求</dt>
      <dd>
        <router-link
          v-if="item?.requirement_id"
          class="fu-link"
          :to="{ path: `/projects/${item.project_id}`, query: { tab: 'requirements' } }"
          :title="item.requirement_title || '看所属需求'"
        >
          {{ item.requirement_title || '需求' }}
        </router-link>
        <span v-else>未关联需求</span>
      </dd>
    </div>
    <div class="fu-field">
      <dt>需求文档</dt>
      <dd>
        <a
          v-if="item?.doc_title"
          class="fu-link"
          :href="item.doc_url || '#'"
          :target="item.doc_url && !item.doc_url.startsWith('/') ? '_blank' : undefined"
          rel="noopener"
        >
          {{ item.doc_title }}
        </a>
        <span v-else>未关联</span>
      </dd>
    </div>
    <div class="fu-field">
      <dt>哪一轮验收打的</dt>
      <dd>
        <router-link
          v-if="item?.round_no && item?.project_id"
          class="fu-link"
          :to="{ path: `/projects/${item.project_id}`, query: { tab: 'rounds' } }"
          :title="item.rejected_at ? `打回时间 ${formatDateTime(item.rejected_at)}` : '查看验收轮次'"
        >
          第 {{ item.round_no }} 轮
        </router-link>
        <span v-else>—</span>
      </dd>
    </div>
    <div class="fu-field">
      <dt>创建时间</dt>
      <dd class="tabular-nums">{{ formatDateTime(item?.created_at) || '—' }}</dd>
    </div>
    <!-- 截止日期：度量页的「未来 1 天内到期 / 已逾期」就数它。
         可空 —— 没定就是不进那两个数，不硬编一个假日期。
         值语义：mode="date" 的 modelValue 是**本地当天 0 点的毫秒时间戳**，
         存库时由父组件换算成当天 23:59:59。 -->
    <div class="fu-field">
      <dt>截止日期</dt>
      <dd class="fu-due">
        <div class="fu-due-picker">
          <YzDatePicker
            mode="date"
            :model-value="dueTs"
            :loading="savingDue"
            :disabled="!item?.id"
            clearable
            placeholder="未定"
            aria-label="截止日期"
            @update:model-value="$emit('save-due', $event)"
          />
        </div>
        <span v-if="overdueNow" class="fu-due-overdue">已逾期</span>
      </dd>
    </div>
    <!-- 优先级只在真的与严重度不同时才出现：
         priority 是 severity 的副本（新建工单、验收打回都写同一个值），
         两个字段并排显示会让用户以为数据打架。历史数据里真有过 P1/P2
         不一致的情况（旧种子行），那时才值得单独指出来。 -->
    <div v-if="priorityDiffers" class="fu-field">
      <dt>优先级（与严重度不同）</dt>
      <dd>
        <span class="yz-pill" :class="`yz-pill--${item?.priority || 'P3'}`">
          {{ item?.priority || '—' }}
        </span>
      </dd>
    </div>
    <div class="fu-field">
      <dt>被退回过几次</dt>
      <dd class="tabular-nums">{{ item?.reopen_count ?? 0 }}</dd>
    </div>
  </dl>
</template>

<script setup>
import { formatDateTime } from '../../utils/format.js'
import { severityHint } from '../../terms.js'
import YzDatePicker from '../ui/YzDatePicker.vue'

defineProps({
  item: { type: Object, default: null },
  /** 项目名（列表接口只给 project_id，这里补一个人类可读的名字） */
  projectName: { type: String, default: '' },
  /** 截止日期在日期选择器里是毫秒时间戳；没有就是 null */
  dueTs: { type: Number, default: null },
  savingDue: { type: Boolean, default: false },
  overdueNow: { type: Boolean, default: false },
  priorityDiffers: { type: Boolean, default: false },
})

defineEmits(['save-due'])
</script>

<style scoped>
/* 字段区：三列属性面板 */
.fu-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.875rem 1.25rem;
  margin: 0 0 1.25rem;
  padding: 0.875rem 1rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  background: var(--yz-panel);
}

.fu-field {
  min-width: 0;
}

.fu-field dt {
  font-size: var(--yz-text-micro);
  font-weight: 500;
  line-height: 14px;
  letter-spacing: 0.03em;
  color: var(--yz-ink-ghost);
  margin-bottom: 0.25rem;
}

.fu-field dd {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 0.375rem;
  font-size: var(--yz-text-body);
  line-height: 1.5;
  font-weight: 500;
  color: var(--yz-ink);
  word-break: break-word;
}

.fu-link {
  color: var(--yz-accent);
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.fu-link:hover {
  color: var(--yz-accent-hover);
}
.fu-link:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: 2px;
}

.fu-due {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 0.5rem;
  min-width: 0;
}
/* 宽度挂在包裹层：YzDatePicker 的根是 PopoverRoot（不渲染 DOM），class 落不到触发器上 */
.fu-due-picker {
  flex: 1 1 auto;
  min-width: 0;
}
.fu-due-overdue {
  flex: none;
  white-space: nowrap;
  font-size: var(--yz-text-caption);
  color: var(--yz-danger-strong);
  font-weight: 600;
}

@media (max-width: 640px) {
  .fu-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .fu-fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
