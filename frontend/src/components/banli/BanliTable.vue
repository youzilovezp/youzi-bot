<template>
  <div class="bl-table-wrap">
    <div class="bl-tools">
      <div class="bl-sort">
        <YzSelect v-model="sort" aria-label="排序方式" :options="SORT_OPTIONS" />
      </div>
      <div class="bl-sort">
        <YzSelect v-model="group" aria-label="分组方式" :options="GROUP_OPTIONS" />
      </div>
      <button
        type="button"
        class="bl-tool-btn"
        :class="{ 'bl-tool-btn--on': compact }"
        :aria-pressed="compact"
        @click="compact = !compact"
      >
        <LucideRows :size="13" aria-hidden="true" />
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
          <LucideSlidersHorizontal :size="13" aria-hidden="true" />
          字段设置
        </button>
        <div v-if="fieldsOpen" class="bl-pop" role="group" aria-label="显示字段">
          <p class="bl-pop-title">显示的字段（工单列固定）</p>
          <div v-for="(f, i) in fields" :key="f.key" class="bl-pop-row">
            <YzCheckbox
              class="bl-pop-check"
              :checked="group === 'status' && f.key === 'status' ? true : f.on"
              :disabled="f.locked || (group === 'status' && f.key === 'status')"
              :aria-label="`显示「${f.label}」列`"
              @update:checked="(v) => setFieldOn(f, v)"
            >
              <span class="bl-pop-row-label">
                {{ f.label }}
                <span v-if="group === 'status' && f.key === 'status'" class="bl-pop-row-note">
                  分组已显示
                </span>
              </span>
            </YzCheckbox>
            <button
              type="button"
              class="bl-pop-move"
              :disabled="i === 0 || f.locked || fields[i - 1].locked"
              :aria-label="`把「${f.label}」往前移`"
              @click="moveField(i, -1)"
            >
              <ArrowUp :size="13" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="bl-pop-move"
              :disabled="i === fields.length - 1"
              :aria-label="`把「${f.label}」往后移`"
              @click="moveField(i, 1)"
            >
              <ArrowDown :size="13" aria-hidden="true" />
            </button>
          </div>
        </div>
      </span>

      <button type="button" class="bl-tool-btn" @click="exportCsv">
        <Download :size="13" aria-hidden="true" />
        导出 CSV
      </button>
      <span class="bl-tools-spacer"></span>
      <span class="bl-count tabular-nums">共 {{ visibleRows.length }} 行</span>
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
                  <ChevronRight
                    class="bl-group-chev"
                    :class="{ 'bl-group-chev--closed': collapsed.has(g.key) }"
                    :size="14"
                    aria-hidden="true"
                  />
                  <span v-if="g.no" class="bl-col-no" aria-hidden="true">{{ g.no }}</span>
                  {{ g.key }}
                  <span class="bl-group-count tabular-nums">{{ g.items.length }}</span>
                </button>
                <button
                  v-if="nextTransitions(g.key).length"
                  type="button"
                  class="bl-group-add"
                  @click="emit('add', g.key)"
                >
                  <LucidePlus :size="13" aria-hidden="true" />
                  添加卡片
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
                    <span v-if="item.severity" class="yz-pill" :class="`yz-pill--${severityKey(item.severity)}`">
                      {{ item.severity }}
                    </span>
                    <span v-else class="bl-td--ghost">—</span>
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
                    <span class="yz-pill" :class="`yz-pill--${item.status}`">
                      <span class="yz-dot" :class="`yz-dot--${item.status}`" aria-hidden="true" />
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
                  <div class="yz-action-cell">
                    <UndoButton :item="item" @undo="emit('undo', item)" />
                    <span v-if="!item.can_undo" class="bl-td-act-empty" aria-hidden="true">—</span>
                  </div>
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
      description="切到看板视图，在列底点「添加卡片」建一个。"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, ChevronRight, Download, LucidePlus, LucideRows, LucideSlidersHorizontal } from '@lucide/vue'
import EmptyState from '../EmptyState.vue'
import UndoButton from '../UndoButton.vue'
import YzCheckbox from '../ui/YzCheckbox.vue'
import YzSelect from '../ui/YzSelect.vue'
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

/** 严重度药丸的变体键：app.css 的 .yz-pill--P0..P3 已经按状态色给好了四种语义 */
function severityKey(level) {
  const lv = String(level || '').toUpperCase()
  return ['P0', 'P1', 'P2', 'P3'].includes(lv) ? lv : 'P3'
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

<style scoped>
/* 表格面板：数据表面不透明。密集行是主体 —— 行高靠 padding 压，不靠阴影/分隔线堆叠。 */
.bl-table-wrap {
  padding: 0.75rem;
  background: var(--yz-card);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  box-shadow: var(--yz-shadow-panel);
}

.bl-tools {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}
.bl-tools-spacer {
  flex: 1;
}

/* 控件原语的外层不接收 class，宽度锁在包裹层上 */
.bl-sort {
  width: 9.5rem;
  max-width: 100%;
}
.bl-sort :deep(.yz-select),
.bl-sort :deep(.yz-select__trigger) {
  width: 100%;
}

.bl-tool-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.25rem;
  height: var(--yz-control-h);
  padding: 0 0.625rem;
  border: 1px solid var(--yz-line-strong);
  border-radius: var(--yz-radius-control);
  background: var(--yz-card);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-sm);
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    border-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.bl-tool-btn:hover {
  background: var(--yz-hover);
  border-color: var(--yz-line-emphasis);
  color: var(--yz-ink);
}
.bl-tool-btn--on {
  background: var(--yz-selection-bg);
  border-color: var(--yz-selection-border);
  color: var(--yz-selection-text);
}

.bl-count {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}

.bl-table-scroll {
  overflow-x: auto;
}

.bl-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--yz-text-sm);
}
.bl-table th,
.bl-table td {
  padding: 0.5rem 0.75rem;
  text-align: left;
  vertical-align: middle;
}
.bl-table th {
  border-bottom: 1px solid var(--yz-line);
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  white-space: nowrap;
}
/* 紧凑模式：行距再压一档，一屏多看几行 */
.bl-table--compact th,
.bl-table--compact td {
  padding: 0.25rem 0.5rem;
}

/* 行：悬停给底色（不透明、只改底色），光感不落数据行 */
.bl-row {
  cursor: pointer;
  transition: background-color var(--yz-dur) var(--yz-ease);
}
.bl-row:hover td {
  background: var(--yz-hover);
}
.bl-row:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: -2px;
}

.bl-td--task {
  min-width: 14rem;
}
.bl-td--ghost {
  color: var(--yz-ink-ghost);
}

.bl-task-code {
  margin-right: 0.375rem;
  color: var(--yz-ink-ghost);
  font-variant-numeric: tabular-nums;
}
.bl-task-title {
  color: var(--yz-ink);
  font-weight: 500;
}

.bl-card-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}
.bl-face {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: 50%;
  background: var(--yz-accent-tint);
  color: var(--yz-accent-on-tint);
  font-size: var(--yz-text-micro);
  font-style: normal;
  font-weight: 600;
}

/* 缺陷入口（表格）：卡片就是需求，这个按钮就是「这条需求目前有哪些缺陷」 */
.bl-td-defects {
  display: inline-flex;
  align-items: center;
  height: 1.375rem;
  padding: 0 0.5rem;
  border: 1px solid var(--yz-warning-border);
  border-radius: var(--yz-radius-control);
  background: var(--yz-warning-tint);
  color: var(--yz-warning);
  font-size: var(--yz-text-caption);
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color var(--yz-dur) var(--yz-ease);
}
.bl-td-defects:hover {
  border-color: var(--yz-warning);
}

/* 分组头：一整行压 well 底色，组名与计数在同一行里 */
.bl-group-row td {
  background: var(--yz-well);
  border-top: 1px solid var(--yz-line);
  border-bottom: 1px solid var(--yz-line);
}
.bl-group-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  padding: 0.25rem 0;
  border: 0;
  background: transparent;
  color: var(--yz-ink);
  font-size: var(--yz-text-sm);
  font-weight: 600;
  cursor: pointer;
}
.bl-group-chev {
  flex: none;
  color: var(--yz-ink-ghost);
  transition: transform var(--yz-dur) var(--yz-ease);
}
.bl-group-chev--closed {
  transform: rotate(0deg);
}
.bl-group-chev:not(.bl-group-chev--closed) {
  transform: rotate(90deg);
}
.bl-col-no {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  min-width: 1.125rem;
  height: 1.125rem;
  padding: 0 0.25rem;
  border: 1px solid var(--yz-line);
  border-radius: 0.25rem;
  background: var(--yz-card);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-micro);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.bl-group-count {
  padding: 0 0.375rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-card);
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  font-weight: 400;
}
.bl-group-add {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  min-height: 26px;
  margin-left: 0.75rem;
  border: 0;
  background: transparent;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  cursor: pointer;
  transition: color var(--yz-dur) var(--yz-ease);
}
.bl-group-add:hover {
  color: var(--yz-ink);
}
/* 命中区 ≥24×24（WCAG 2.5.8）：视觉保持紧凑，伪元素扩大可点范围 */
.bl-group-add::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: max(100%, 24px);
  height: max(100%, 26px);
  transform: translate(-50%, -50%);
}

.bl-table .bl-th-act,
.bl-table .bl-td-act {
  width: 4.5rem;
  text-align: right;
  white-space: nowrap;
}
.bl-td-act-empty {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}

/* 字段设置浮层：浮层可以带阴影（它离开了页面平面） */
.bl-pop-anchor {
  position: relative;
}
.bl-pop {
  position: absolute;
  right: 0;
  top: calc(100% + 6px);
  z-index: 20;
  width: 14rem;
  padding: 0.5rem;
  background: var(--yz-raised);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  box-shadow: var(--yz-shadow-popover);
}
.bl-pop-title {
  margin: 0 0 0.375rem;
  padding: 0 0.25rem;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.bl-pop-row {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  padding: 0.25rem;
  border-radius: var(--yz-radius-control);
  font-size: var(--yz-text-sm);
}
.bl-pop-row:hover {
  background: var(--yz-hover);
}
.bl-pop-check {
  flex: 1;
  min-width: 0;
}
.bl-pop-row-label {
  flex: 1;
  min-width: 0;
  color: var(--yz-ink-soft);
}
.bl-pop-row-note {
  margin-left: 0.25rem;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.bl-pop-move {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: var(--yz-radius-control);
  background: transparent;
  color: var(--yz-ink-ghost);
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.bl-pop-move:hover:not(:disabled) {
  background: var(--yz-well);
  color: var(--yz-ink);
}
.bl-pop-move:disabled {
  opacity: 0.35;
  cursor: default;
}

.bl-state {
  padding: 1.25rem 0;
  margin: 0;
  color: var(--yz-ink-ghost);
}
</style>
