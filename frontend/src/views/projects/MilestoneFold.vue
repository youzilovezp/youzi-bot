<script setup>
/**
 * 里程碑折叠块。
 *
 * 为什么默认展开：里程碑是健康度（逾期数）的直接输入，
 * 收起来用户第一眼看不出「逾期里程碑」这个数从哪来、去哪维护。
 */
import { computed, reactive, ref } from 'vue'
import { notify } from '../../feedback.js'
import { formatDate } from '../../utils/format.js'
import { tableHeightFor } from '../../utils/tableHeight.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzDatePicker from '../../components/ui/YzDatePicker.vue'
import YzInput from '../../components/ui/YzInput.vue'

const props = defineProps({
  milestones: { type: Array, default: () => [] },
  canMaintain: { type: Boolean, default: false },
  /** 正在跑的整页写操作（'milestone'） */
  busy: { type: String, default: null },
  /** 正在处理的行 id */
  busyId: { type: String, default: null },
})

const emit = defineEmits(['add', 'move'])

const open = ref(true)
const msForm = reactive({ name: '', planned_at: null })

const tableHeight = computed(() => tableHeightFor(props.milestones))

function submit() {
  if (!msForm.name.trim()) {
    notify.warning('里程碑名不能为空')
    return
  }
  emit('add', {
    name: msForm.name.trim(),
    // YzDatePicker 的 formattedValue 给的是 'yyyy-MM-dd' 字符串；
    // 判 number 是老 n-date-picker 时代留下的兜底（它给时间戳），留着不亏。
    planned_at:
      typeof msForm.planned_at === 'number'
        ? new Date(msForm.planned_at).toISOString().slice(0, 10)
        : msForm.planned_at || null,
    done: () => {
      msForm.name = ''
      msForm.planned_at = null
    },
  })
}
</script>

<template>
  <details class="ov-fold" :open="open" @toggle="open = $event.target.open">
    <summary class="ov-fold-head" :aria-expanded="open ? 'true' : 'false'">
      <span class="ov-fold-title">里程碑</span>
      <span class="ov-fold-count tabular-nums">{{ milestones.length }}</span>
      <span class="ov-fold-note">过期未完成的计入「逾期里程碑」</span>
    </summary>

    <div class="ov-fold-body">
      <div class="ov-inline-form">
        <div>
          <label class="yz-field-label" for="ms-name">里程碑名</label>
          <div class="ov-ms-name">
            <YzInput
              id="ms-name"
              v-model="msForm.name"
              placeholder="如：接口联调完成"
              :maxlength="200"
            />
          </div>
        </div>
        <div>
          <span class="yz-field-label">计划日期</span>
          <div class="ov-ms-date">
            <YzDatePicker
              v-model:formatted-value="msForm.planned_at"
              mode="date"
              placeholder="选择计划日期"
              clearable
              aria-label="里程碑计划日期"
            />
          </div>
        </div>
        <YzButton
          variant="primary"
          :loading="busy === 'milestone'"
          :disabled="busy === 'milestone'"
          @click="submit"
        >
          加里程碑
        </YzButton>
      </div>

      <div class="yz-table-panel">
        <vxe-table
          show-overflow="title"
          :data="milestones"
          :height="tableHeight"
          empty-text="还没有里程碑。填上面的表单加第一个。"
        >
          <vxe-column field="name" title="名称" min-width="180" />
          <vxe-column field="status" title="状态" width="118">
            <template #default="{ row }">
              <span class="yz-pill" :class="`yz-pill--${row.status}`">
                <i class="yz-dot" :class="`yz-dot--${row.status}`" aria-hidden="true" />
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
              <div class="yz-action-cell">
                <template v-if="canMaintain">
                  <YzButton
                    v-if="row.status === '未开始'"
                    size="sm"
                    :disabled="busyId === row.id"
                    @click="emit('move', row, '进行中')"
                  >
                    开始
                  </YzButton>
                  <template v-else-if="row.status === '进行中'">
                    <YzButton
                      size="sm"
                      variant="primary"
                      :disabled="busyId === row.id"
                      @click="emit('move', row, '已完成')"
                    >
                      完成
                    </YzButton>
                    <YzButton
                      size="sm"
                      :disabled="busyId === row.id"
                      @click="emit('move', row, '已延期')"
                    >
                      延期
                    </YzButton>
                  </template>
                  <template v-else-if="row.status === '已延期'">
                    <YzButton
                      size="sm"
                      :disabled="busyId === row.id"
                      @click="emit('move', row, '进行中')"
                    >
                      恢复
                    </YzButton>
                    <YzButton
                      size="sm"
                      variant="primary"
                      :disabled="busyId === row.id"
                      @click="emit('move', row, '已完成')"
                    >
                      完成
                    </YzButton>
                  </template>
                </template>
                <span v-if="row.status === '已完成'" class="yz-note yz-note--inline">已完成</span>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
      </div>
    </div>
  </details>
</template>

<style scoped>
/* 折叠块：默认收起时只有一行，展开后才是一整块表单与表格 */
.ov-fold {
  margin-top: 1rem;
  padding: 0 0.875rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-control);
  background: var(--yz-card);
}
.ov-fold-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0.5rem;
  padding: 0.75rem 0;
  cursor: pointer;
  list-style: none;
}
.ov-fold-head::-webkit-details-marker {
  display: none;
}
.ov-fold-head::before {
  content: '▸';
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-faint);
  transition: transform var(--yz-dur) var(--yz-ease);
}
.ov-fold[open] .ov-fold-head::before {
  transform: rotate(90deg);
}
.ov-fold-head:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 2px;
  border-radius: var(--yz-radius-control);
}
.ov-fold-title {
  font-size: var(--yz-text-title);
  font-weight: 600;
}
.ov-fold-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 1.25rem;
  height: 1.25rem;
  padding: 0 0.375rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-well);
  font-size: var(--yz-text-micro);
  font-weight: 600;
  color: var(--yz-ink-soft);
}
.ov-fold-note {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-faint);
}
.ov-fold-body {
  min-width: 0;
  padding-bottom: 0.5rem;
}
.ov-inline-form {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}
.ov-inline-form .yz-field-label {
  display: block;
  margin-bottom: 0.25rem;
}
.ov-ms-name {
  width: 14rem;
  max-width: 100%;
}
.ov-ms-date {
  width: 11rem;
  max-width: 100%;
}
.yz-note--inline {
  margin: 0;
}

/* 里程碑四态：未开始=空闲、进行中=处理中、已完成=完成、已延期=待办 */
.yz-pill--未开始 {
  color: var(--yz-pill-idle-fg);
  background: var(--yz-pill-idle-bg);
}
.yz-dot--未开始 {
  background: var(--yz-state-idle);
}
.yz-pill--进行中 {
  color: var(--yz-pill-active-fg);
  background: var(--yz-pill-active-bg);
}
.yz-dot--进行中 {
  background: var(--yz-state-active);
}
.yz-pill--已完成 {
  color: var(--yz-pill-done-fg);
  background: var(--yz-pill-done-bg);
}
.yz-dot--已完成 {
  background: var(--yz-state-done);
}
.yz-pill--已延期 {
  color: var(--yz-pill-pending-fg);
  background: var(--yz-pill-pending-bg);
}
.yz-dot--已延期 {
  background: var(--yz-state-pending);
}
</style>
