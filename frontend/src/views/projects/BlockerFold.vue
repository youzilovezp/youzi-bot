<script setup>
/**
 * 阻塞项折叠块。
 *
 * 默认收起：阻塞项是「有就处理」的东西，没有就不该占首屏；
 * summary 上的数字只数尚未解除的，展开后表格里已解除的也留着（有痕迹）。
 */
import { computed, reactive, ref } from 'vue'
import { notify } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'
import { tableHeightFor } from '../../utils/tableHeight.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzInput from '../../components/ui/YzInput.vue'
import YzSelect from '../../components/ui/YzSelect.vue'

const props = defineProps({
  blockers: { type: Array, default: () => [] },
  busy: { type: String, default: null },
  busyId: { type: String, default: null },
})

const emit = defineEmits(['add', 'clear'])

const open = ref(false)
const blkForm = reactive({ title: '', level: '中' })
const levelOptions = ['高', '中', '低'].map((v) => ({ label: v, value: v }))

/** 还没解除的阻塞项数（已解除的不算） */
const openCount = computed(() => props.blockers.filter((b) => !b.cleared_at).length)
const tableHeight = computed(() => tableHeightFor(props.blockers))

function submit() {
  if (!blkForm.title.trim()) {
    notify.warning('阻塞描述不能为空')
    return
  }
  emit('add', {
    title: blkForm.title.trim(),
    level: blkForm.level,
    done: () => {
      blkForm.title = ''
    },
  })
}
</script>

<template>
  <details class="ov-fold" :open="open" @toggle="open = $event.target.open">
    <summary class="ov-fold-head" :aria-expanded="open ? 'true' : 'false'">
      <span class="ov-fold-title">阻塞项</span>
      <span class="ov-fold-count tabular-nums">{{ openCount }}</span>
      <span class="ov-fold-note">尚未解决的阻塞，计入上方统计</span>
    </summary>

    <div class="ov-fold-body">
      <div class="ov-inline-form">
        <div class="ov-blk-title-wrap">
          <label class="yz-field-label" for="blk-title">阻塞描述</label>
          <YzInput
            id="blk-title"
            v-model="blkForm.title"
            placeholder="卡在哪里"
            :maxlength="200"
          />
        </div>
        <div>
          <span class="yz-field-label">级别</span>
          <div class="ov-level-select">
            <YzSelect
              aria-label="级别"
              v-model="blkForm.level"
              :options="levelOptions"
            />
          </div>
        </div>
        <YzButton
          variant="primary"
          :loading="busy === 'blocker'"
          :disabled="busy === 'blocker'"
          @click="submit"
        >
          登记阻塞
        </YzButton>
      </div>

      <div class="yz-table-panel">
        <vxe-table
          show-overflow="title"
          :data="blockers"
          :height="tableHeight"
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
              <div class="yz-action-cell">
                <YzButton
                  v-if="!row.cleared_at"
                  size="sm"
                  :disabled="busyId === row.id"
                  @click="emit('clear', row)"
                >
                  解除
                </YzButton>
                <span v-else class="yz-note yz-note--inline">已解除</span>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
      </div>
    </div>
  </details>
</template>

<style scoped>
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
.ov-blk-title-wrap {
  flex: 1;
  min-width: 14rem;
}
.ov-level-select {
  width: 6.5rem;
}
.yz-note--inline {
  margin: 0;
}
</style>
