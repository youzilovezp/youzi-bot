<script setup>
/**
 * 「谁在负责」：指派研发 + 接手记录。
 *
 * 「提交验收」是研发在这个项目里最关键的一步，放在表格行内；
 * 能不能提交由后端给的 can_submit 说了算（规则只有一份，见父组件注释）。
 */
import { computed, reactive } from 'vue'
import { notify } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'
import { tableHeightFor } from '../../utils/tableHeight.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzSelect from '../../components/ui/YzSelect.vue'

const props = defineProps({
  assignments: { type: Array, default: () => [] },
  /** 研发候选（只有研发角色能接手） */
  devOptions: { type: Array, default: () => [] },
  busy: { type: String, default: null },
  busyId: { type: String, default: null },
})

const emit = defineEmits(['add', 'end', 'submit-acceptance'])

const asgForm = reactive({ dev_id: null, role: '主责' })
const roleOptions = ['主责', '协作'].map((v) => ({ label: v, value: v }))

const tableHeight = computed(() => tableHeightFor(props.assignments))

/** 提交按钮只在后端说能提交时出现：前端自己判会给出点了必定 403 的按钮 */
function canSubmit(row) {
  return Boolean(row?.in_hand && row?.can_submit)
}

function submit() {
  if (!asgForm.dev_id) {
    notify.warning('先选一个研发')
    return
  }
  emit('add', {
    dev_id: asgForm.dev_id,
    role: asgForm.role,
    done: () => {
      asgForm.dev_id = null
    },
  })
}
</script>

<template>
  <section class="ov-section">
    <h4 class="ov-section-title">谁在负责</h4>

    <div class="ov-inline-form">
      <div>
        <span class="yz-field-label yz-field-label--required">选人</span>
        <div class="ov-dev-select">
          <YzSelect
            aria-label="研发"
            v-model="asgForm.dev_id"
            :options="devOptions"
            placeholder="选研发"
          />
        </div>
      </div>
      <div>
        <span class="yz-field-label">担任角色</span>
        <div class="ov-role-select">
          <YzSelect
            aria-label="角色"
            v-model="asgForm.role"
            :options="roleOptions"
          />
        </div>
      </div>
      <YzButton
        variant="primary"
        :loading="busy === 'assignment'"
        :disabled="busy === 'assignment'"
        @click="submit"
      >
        指派
      </YzButton>
    </div>

    <div class="yz-table-panel">
      <vxe-table
        show-overflow="title"
        :data="assignments"
        :height="tableHeight"
        empty-text="还没有指派。选一个人点「指派」，把他加进这个项目的负责人。"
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
        <vxe-column title="操作" width="230">
          <template #default="{ row }">
            <div class="yz-action-cell">
              <YzButton
                v-if="row.in_hand && canSubmit(row)"
                size="sm"
                variant="primary"
                :disabled="busyId === row.id"
                @click="emit('submit-acceptance', row)"
              >
                提交验收
              </YzButton>
              <YzButton
                v-if="row.in_hand"
                size="sm"
                :disabled="busyId === row.id"
                @click="emit('end', row)"
              >
                结束
              </YzButton>
              <span v-else class="yz-note yz-note--inline">已交接</span>
            </div>
          </template>
        </vxe-column>
      </vxe-table>
    </div>
  </section>
</template>

<style scoped>
.ov-section {
  margin-top: 1.5rem;
}
.ov-section-title {
  margin: 0 0 0.625rem;
  font-size: var(--yz-text-title);
  font-weight: 600;
  letter-spacing: -0.01em;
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
.ov-dev-select {
  width: 11rem;
  max-width: 100%;
}
.ov-role-select {
  width: 7rem;
}
.yz-note--inline {
  margin: 0;
}
</style>
