<template>
  <div class="bl-table-wrap">
    <div class="bl-tools">
      <n-select
        v-model:value="sort"
        size="small"
        class="bl-sort"
        aria-label="排序方式"
        :options="SORT_OPTIONS"
      />
      <n-select
        v-model:value="group"
        size="small"
        class="bl-sort"
        aria-label="分组方式"
        :options="GROUP_OPTIONS"
      />
      <button
        type="button"
        class="bl-tool-btn"
        :class="{ 'bl-tool-btn--on': compact }"
        :aria-pressed="compact"
        @click="compact = !compact"
      >
        紧凑模式
      </button>

      <span class="bl-pop-anchor">
        <button
          type="button"
          class="bl-tool-btn"
          :class="{ 'bl-tool-btn--on': fieldsOpen }"
          :aria-expanded="fieldsOpen"
          aria-haspopup="true"
          @click="fieldsOpen = !fieldsOpen"
        >
          字段设置
        </button>
        <div v-if="fieldsOpen" class="bl-pop" role="group" aria-label="显示字段">
          <p class="bl-pop-title">显示的字段（工单列固定）</p>
          <div v-for="(f, i) in fields" :key="f.key" class="bl-pop-row">
            <label class="bl-pop-check">
              <n-checkbox
                :checked="group === 'status' && f.key === 'status' ? true : f.on"
                :disabled="f.locked || (group === 'status' && f.key === 'status')"
                :aria-label="`显示「${f.label}」列`"
                @update:checked="(v) => setFieldOn(f, v)"
              />
              <span class="bl-pop-row-label">
                {{ f.label }}
                <span v-if="group === 'status' && f.key === 'status'" class="bl-pop-row-note">
                  分组已显示
                </span>
              </span>
            </label>
            <button
              type="button"
              class="bl-pop-move"
              :disabled="i === 0 || f.locked || fields[i - 1].locked"
              :aria-label="`把「${f.label}」往前移`"
              @click="moveField(i, -1)"
            >
              ↑
            </button>
            <button
              type="button"
              class="bl-pop-move"
              :disabled="i === fields.length - 1"
              :aria-label="`把「${f.label}」往后移`"
              @click="moveField(i, 1)"
            >
              ↓
            </button>
          </div>
        </div>
      </span>

      <button type="button" class="bl-tool-btn" @click="exportCsv">导出 CSV</button>
      <span class="bl-tools-spacer"></span>
      <span class="bl-count">共 {{ visibleRows.length }} 行</span>
    </div>

    <div v-if="visibleRows.length" class="bl-table-scroll">
      <table class="bl-table" :class="{ 'bl-table--compact': compact }">
        <thead>
          <tr>
            <th v-for="f in visibleFields" :key="f.key" scope="col">{{ f.label }}</th>
            <th class="bl-th-act" scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="g in groups" :key="g.key">
            <tr v-if="g.header" class="bl-group-row">
              <td :colspan="visibleFields.length + 1">
                <button
                  type="button"
                  class="bl-group-btn"
                  :aria-expanded="!collapsed.has(g.key)"
                  @click="toggleGroup(g.key)"
                >
                  <span
                    class="bl-group-chev"
                    :class="{ 'bl-group-chev--closed': collapsed.has(g.key) }"
                    aria-hidden="true"
                  >
                    ▾
                  </span>
                  <span v-if="g.no" class="bl-col-no" aria-hidden="true">{{ g.no }}</span>
                  {{ g.key }}
                  <span class="bl-group-count">{{ g.items.length }}</span>
                </button>
                <button
                  v-if="nextTransitions(g.key).length"
                  type="button"
                  class="bl-group-add"
                  @click="emit('add', g.key)"
                >
                  ＋ 添加卡片
                </button>
              </td>
            </tr>
            <template v-if="!g.header || !collapsed.has(g.key)">
              <tr
                v-for="item in g.items"
                :key="`${g.key}:${item.id}`"
                class="bl-row"
                tabindex="0"
                :aria-label="`${item.code || ''} ${item.title}`.trim()"
                @click="emit('open', item)"
                @keydown.enter.prevent="emit('open', item)"
                @keydown.space.prevent="emit('open', item)"
              >
                <td v-for="f in visibleFields" :key="f.key" :class="cellClass(f.key)">
                  <template v-if="f.key === 'task'">
                    <span class="bl-task-code">{{ item.code }}</span>
                    <span class="bl-task-title">{{ item.title }}</span>
                  </template>
                  <template v-else-if="f.key === 'severity'">
                    <span v-if="item.severity" class="bl-tag" :class="severityClass(item.severity)">
                      {{ item.severity }}
                    </span>
                    <span v-else>—</span>
                  </template>
                  <template v-else-if="f.key === 'assignee'">
                    <span v-if="item.assignee_name" class="bl-card-chip">
                      <i class="bl-face" aria-hidden="true">{{ initial(item.assignee_name) }}</i>
                      {{ item.assignee_name }}
                    </span>
                    <span v-else class="bl-td--ghost">未指派</span>
                  </template>
                  <template v-else-if="f.key === 'defects'">
                    <button
                      v-if="item.defect_count > 0"
                      type="button"
                      class="bl-td-defects"
                      :aria-label="`看这条需求的 ${item.defect_count} 条缺陷`"
                      @click.stop="emit('defects', item)"
                    >
                      缺陷 {{ item.defect_count }}
                    </button>
                    <span v-else class="bl-td--ghost">—</span>
                  </template>
                  <template v-else-if="f.key === 'created_at'">
                    {{ item.created_at ? formatDateCompact(item.created_at) : '—' }}
                  </template>
                  <template v-else-if="f.key === 'status'">
                    <span class="pm-status-pill bl-status-cell" :class="`pm-status-pill--${item.status}`">
                      <span class="pm-dot" :class="`pm-dot--${item.status}`" aria-hidden="true" />
                      {{ item.status }}
                    </span>
                  </template>
                  <template v-else-if="f.key === 'reopen'">
                    {{ item.reopen_count || 0 }}
                  </template>
                  <template v-else-if="f.key === 'project'">
                    <span v-if="item.project_name" :title="item.project_name">
                      {{ item.project_name }}
                    </span>
                    <span v-else class="bl-td--ghost">—</span>
                  </template>
                  <template v-else>
                    <span :title="String(item[f.key] ?? '')">{{ item[f.key] || '—' }}</span>
                  </template>
                </td>
                <td class="bl-td-act" @click.stop>
                  <UndoButton :item="item" quaternary @undo="emit('undo', item)" />
                  <span v-if="!item.can_undo" class="bl-td-act-empty" aria-hidden="true">—</span>
                </td>
              </tr>
            </template>
          </template>
        </tbody>
      </table>
    </div>

    <EmptyState
      v-else
      class="bl-state"
      title="当前范围内还没有工单"
      description="切到看板视图，在列底点「＋ 添加卡片」建一个。"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import EmptyState from '../EmptyState.vue'
import UndoButton from '../UndoButton.vue'
import { formatDateCompact } from '../../utils/format.js'
import { notify } from '../../feedback.js'
import { FOLLOW_UP_STATUSES, nextTransitions } from '../../followUpState.js'

const props = defineProps({
  /** 当前看板范围内的工单（/api/follow-ups） */
  rows: { type: Array, default: () => [] },
  /** 跨项目看板：默认把「项目」列打开 */
  showProject: { type: Boolean, default: false },
  /** 项目 1:1 配对的表格配置（来自 GET /api/projects/{id}/table） */
  tableConfig: { type: Object, default: null },
  /** 表格 id：带上时用户改视图配置会持久化到这个项目唯一的表格 */
  tableId: { type: String, default: '' },
})
const emit = defineEmits(['open', 'add', 'undo', 'config-change', 'defects'])

const SORT_OPTIONS = [
  { label: '默认排序', value: 'default' },
  { label: '严重度优先', value: 'severity' },
  { label: '最新创建', value: 'created_desc' },
  { label: '最早创建', value: 'created_asc' },
  { label: '标题', value: 'title' },
]
const GROUP_OPTIONS = [
  { label: '按状态分组', value: 'status' },
  { label: '不分组', value: 'none' },
]
const SEVERITY_RANK = { P0: 0, P1: 1, P2: 2, P3: 3 }

const sort = ref('default')
const group = ref('status')
const compact = ref(false)
const collapsed = reactive(new Set())
const fieldsOpen = ref(false)

/** 初始值：优先用这张配对表格已存的配置 */
const initialCfg = props.tableConfig || {}
if (initialCfg.sort_by) sort.value = initialCfg.sort_by
if (initialCfg.group_by) group.value = initialCfg.group_by
if (typeof initialCfg.compact === 'boolean') compact.value = initialCfg.compact

/** 可见字段（顺序即列顺序；task 列是锁定列，不能关也不能挪） */
const fields = reactive([
  { key: 'task', label: '卡片', on: true, locked: true },
  { key: 'severity', label: '严重度', on: true, locked: false },
  { key: 'source', label: '来源', on: true, locked: false },
  { key: 'assignee', label: '负责人', on: true, locked: false },
  { key: 'defects', label: '缺陷', on: true, locked: false },
  { key: 'created_at', label: '创建日期', on: true, locked: false },
  { key: 'status', label: '状态', on: true, locked: false },
  { key: 'project', label: '项目', on: false, locked: false },
  { key: 'reopen', label: '重开次数', on: false, locked: false },
])

watch(
  () => props.showProject,
  (v) => {
    const f = fields.find((x) => x.key === 'project')
    if (f) f.on = Boolean(v)
  },
  { immediate: true },
)

// 应用这张配对表格已存的列配置（换项目时跟着新项目的表格走）
watch(
  () => [props.tableId, props.tableConfig],
  () => {
    const cfg = props.tableConfig
    if (!cfg) return
    sort.value = cfg.sort_by || 'default'
    group.value = cfg.group_by || 'status'
    compact.value = Boolean(cfg.compact)
    if (Array.isArray(cfg.fields) && cfg.fields.length) {
      const byKey = new Map(fields.map((f) => [f.key, f]))
      const ordered = []
      for (const item of cfg.fields) {
        const f = byKey.get(item.key)
        if (!f) continue
        if (!f.locked && typeof item.on === 'boolean') f.on = item.on
        ordered.push(f)
        byKey.delete(f.key)
      }
      for (const f of byKey.values()) ordered.push(f)
      // 保持 locked 的「工单」列在最前
      ordered.sort((a, b) => Number(b.locked) - Number(a.locked))
      fields.splice(0, fields.length, ...ordered)
    }
  },
  { immediate: true }
)

let saveTimer = 0
watch([sort, group, compact, fields], () => {
  if (!props.tableId) return
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => {
    emit('config-change', {
      group_by: group.value,
      sort_by: sort.value,
      compact: compact.value,
      fields: fields.map((f) => ({ key: f.key, on: f.on })),
    })
  }, 400)
})
onUnmounted(() => clearTimeout(saveTimer))

const visibleFields = computed(() =>
  fields.filter(
    (f) => f.on && !(group.value === 'status' && f.key === 'status'),
  ),
)

function setFieldOn(f, v) {
  if (f.locked) return
  // 按状态分组时状态已由分组头展示，不能再单独开关这一列
  if (f.key === 'status' && group.value === 'status') return
  f.on = v
}

function moveField(i, delta) {
  const j = i + delta
  if (j < 0 || j >= fields.length) return
  if (fields[i].locked || fields[j].locked) return
  const tmp = fields[i]
  fields[i] = fields[j]
  fields[j] = tmp
}

const visibleRows = computed(() => {
  const list = props.rows
  const sorted = [...list]
  if (sort.value === 'severity') {
    sorted.sort(
      (a, b) =>
        (SEVERITY_RANK[a.severity] ?? 9) - (SEVERITY_RANK[b.severity] ?? 9) ||
        String(b.created_at || '').localeCompare(String(a.created_at || '')),
    )
  } else if (sort.value === 'created_desc') {
    sorted.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
  } else if (sort.value === 'created_asc') {
    sorted.sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')))
  } else if (sort.value === 'title') {
    sorted.sort((a, b) => String(a.title || '').localeCompare(String(b.title || ''), 'zh'))
  }
  return sorted
})

const groups = computed(() => {
  if (group.value === 'none') {
    return [{ key: '__all__', no: 0, header: false, items: visibleRows.value }]
  }
  return FOLLOW_UP_STATUSES.map((s, i) => ({
    key: s,
    no: i + 1,
    header: true,
    items: visibleRows.value.filter((r) => r.status === s),
  }))
})

function toggleGroup(key) {
  if (collapsed.has(key)) collapsed.delete(key)
  else collapsed.add(key)
}

function cellClass(key) {
  return { 'bl-td--task': key === 'task' }
}

function severityClass(level) {
  const lv = String(level || '').toLowerCase()
  return ['p0', 'p1', 'p2', 'p3'].includes(lv) ? `bl-tag--${lv}` : 'bl-tag--p3'
}

function initial(name) {
  return String(name || '').trim().charAt(0) || '·'
}

/** 导出与表格共用一份取词逻辑，避免「看到的」和「导出的」不是同一批值 */
function textOf(row, key) {
  switch (key) {
    case 'task':
      return `${row.code || ''} ${row.title || ''}`.trim()
    case 'assignee':
      return row.assignee_name || '未指派'
    case 'project':
      return row.project_name || ''
    case 'created_at':
      return row.created_at ? formatDateCompact(row.created_at) : ''
    case 'reopen':
      return String(row.reopen_count || 0)
    default:
      return String(row[key] ?? '')
  }
}

function csvCell(v) {
  const s = String(v ?? '')
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

function exportCsv() {
  const cols = visibleFields.value
  const lines = [
    cols.map((f) => csvCell(f.label)).join(','),
    ...visibleRows.value.map((r) => cols.map((f) => csvCell(textOf(r, f.key))).join(',')),
  ]
  // BOM：Excel 打开 UTF-8 CSV 不带 BOM 会中文乱码
  const blob = new Blob([`\ufeff${lines.join('\r\n')}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `看板-${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
  notify.success(`已导出 ${visibleRows.value.length} 行`)
}

/** 字段浮层点外面关掉（Esc 也关） */
function onDocClick(e) {
  if (!fieldsOpen.value) return
  if (e.target?.closest?.('.bl-pop-anchor')) return
  fieldsOpen.value = false
}
function onDocKey(e) {
  if (e.key === 'Escape') fieldsOpen.value = false
}
onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onDocKey)
})
onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onDocKey)
})
</script>
