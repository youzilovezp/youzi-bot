<template>
  <!-- 保存视图：把「当前筛选」存成名字，下次一键回到同一批卡片。
       视图内容就是一组筛选参数（config），存在后端 saved_views 表。
       私有视图只有自己看得到；共享视图给同项目成员看（后端按 shared 过滤）。 -->
  <div class="sv-wrap">
    <PopoverRoot v-model:open="open">
      <PopoverTrigger as-child>
        <YzButton variant="ghost" class="sv-trigger">
          <Bookmark :size="13" aria-hidden="true" />
          保存视图
          <span v-if="views.length" class="tabular-nums sv-badge">{{ views.length }}</span>
        </YzButton>
      </PopoverTrigger>

      <PopoverPortal>
        <PopoverContent class="sv-panel" :side-offset="6" align="start">
          <div v-if="loadError" class="yz-banner yz-banner--error sv-error" role="alert">
            <span>加载失败：{{ errorText(loadError) }}</span>
            <YzButton @click="load">重试</YzButton>
          </div>

          <!-- 保存当前 -->
          <div class="sv-save">
            <div class="sv-name">
              <YzInput
                v-model="newName"
                placeholder="给这组筛选起个名"
                :maxlength="120"
                aria-label="保存视图名称"
                @keyup.enter="saveCurrent"
              />
            </div>
            <YzCheckbox v-model:checked="newShared">共享给成员</YzCheckbox>
            <YzButton
              variant="primary"
              :loading="saving"
              :disabled="!newName.trim()"
              @click="saveCurrent"
            >
              保存
            </YzButton>
          </div>

          <div v-if="!views.length" class="sv-empty">还没有保存的视图。</div>

          <ul v-else class="sv-list">
            <li v-for="v in views" :key="v.id" class="sv-item">
              <button type="button" class="sv-apply" :title="descText(v)" @click="applyView(v)">
                <span class="sv-item-name">{{ v.name }}</span>
                <span class="sv-item-desc">{{ descText(v) }}</span>
              </button>
              <span class="sv-item-tags">
                <span v-if="v.shared" class="sv-tag" title="共享给成员">共享</span>
                <span v-if="v.owner_id === myId" class="sv-tag sv-tag--mine" title="只有你能改">
                  我的
                </span>
              </span>
              <button
                v-if="v.owner_id === myId"
                type="button"
                class="sv-del"
                :aria-label="`删除视图 ${v.name}`"
                :disabled="deletingId === v.id"
                @click.stop="remove(v)"
              >
                <LucideX :size="13" aria-hidden="true" />
              </button>
            </li>
          </ul>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { Bookmark, LucideX } from '@lucide/vue'
import api from '../api/index.js'
import { currentUser } from '../auth.js'
import { errorText, notify } from '../feedback.js'
import YzButton from './ui/YzButton.vue'
import YzCheckbox from './ui/YzCheckbox.vue'
import YzInput from './ui/YzInput.vue'

const props = defineProps({
  /** 当前筛选条件（Board.vue 的 filters + 范围 + 视图）。存进 config。 */
  config: { type: Object, required: true },
  /** 点某个视图时把它回填给父组件。 */
  onApply: { type: Function, required: true },
})

const views = ref([])
const loadError = ref(null)
const saving = ref(false)
const deletingId = ref(null)
const newName = ref('')
const newShared = ref(false)
const open = ref(false)

const myId = computed(() => currentUser.value?.user_id || currentUser.value?.id)

/** 视图描述：从 config 反推人话，比存一串 JSON 键值有用。 */
function descText(v) {
  const c = v.config || {}
  const parts = []
  if (c.q) parts.push(`关键词「${c.q}」`)
  if (c.assignee) parts.push(`负责人 ${c.assigneeName || c.assignee}`)
  if (c.space) parts.push(`空间 ${c.spaceName || c.space}`)
  if (c.project) parts.push(`项目 ${c.projectName || c.project}`)
  if (c.mine) parts.push('我的工作')
  if (c.view) parts.push(c.view === 'table' ? '表格视图' : '看板视图')
  if (!parts.length) return '无筛选条件'
  return parts.join(' · ')
}

async function load() {
  loadError.value = null
  try {
    views.value = await api.savedViews('follow_up')
  } catch (e) {
    loadError.value = e
  }
}

async function saveCurrent() {
  const name = newName.value.trim()
  if (!name) return
  saving.value = true
  try {
    await api.createSavedView({
      name,
      scope: 'follow_up',
      config: props.config,
      shared: newShared.value,
    })
    notify.success(`已保存视图「${name}」`)
    newName.value = ''
    newShared.value = false
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    saving.value = false
  }
}

function applyView(v) {
  props.onApply(v)
  notify.success(`已切到视图「${v.name}」`)
  // 选完就收：面板留在屏幕上会挡住刚切过去的那批卡片
  open.value = false
}

async function remove(v) {
  deletingId.value = v.id
  try {
    await api.deleteSavedView(v.id)
    notify.success(`已删除视图「${v.name}」`)
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    deletingId.value = null
  }
}

/** 打开面板时才拉：不是每次进看板都要一次请求。 */
watch(open, (show) => {
  if (show) load()
})

onMounted(load)
</script>

<style scoped>
.sv-wrap {
  display: inline-flex;
}

.sv-trigger {
  gap: 0.25rem;
}

.sv-badge {
  display: inline-block;
  min-width: 1.1em;
  padding: 0 0.3125rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-well);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-caption);
}

/* 浮层：它离开了页面平面，所以是唯一允许带阴影的一层；
   内容是筛选器（chrome），不是数据表面。 */
.sv-panel {
  z-index: 60;
  width: min(21.25rem, 78vw);
  padding: 0.75rem;
  background: var(--yz-raised);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  box-shadow: var(--yz-shadow-popover);
}

.sv-save {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
  padding-bottom: 0.625rem;
  margin-bottom: 0.5rem;
  border-bottom: 1px solid var(--yz-line);
}

/* 控件原语的外层不接收 class，宽度锁在包裹层上 */
.sv-name {
  flex: 1 1 8rem;
  min-width: 0;
}
.sv-name :deep(.yz-input) {
  width: 100%;
}

.sv-error {
  margin-bottom: 0.5rem;
}

.sv-empty {
  padding: 0.75rem 0;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}

.sv-list {
  max-height: 16.25rem;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.sv-item {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  padding: 0.375rem 0.25rem;
  border-radius: var(--yz-radius-control);
  transition: background-color var(--yz-dur) var(--yz-ease);
}
.sv-item:hover {
  background: var(--yz-hover);
}

.sv-apply {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 0;
  padding: 2px 4px;
  border: 0;
  border-radius: 3px;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.sv-item-name {
  color: var(--yz-ink);
  font-size: var(--yz-text-body);
}

.sv-item-desc {
  max-width: 100%;
  overflow: hidden;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sv-item-tags {
  display: inline-flex;
  flex: none;
  gap: 0.25rem;
}

.sv-tag {
  padding: 1px 0.375rem;
  border: 1px solid var(--yz-line);
  border-radius: 4px;
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-caption);
}
.sv-tag--mine {
  border-color: var(--yz-selection-border);
  color: var(--yz-accent-on-tint);
}

.sv-del {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: var(--yz-radius-control);
  background: none;
  color: var(--yz-ink-ghost);
  cursor: pointer;
  transition:
    background-color var(--yz-dur) var(--yz-ease),
    color var(--yz-dur) var(--yz-ease);
}
.sv-del:hover:not(:disabled) {
  background: var(--yz-danger-tint);
  color: var(--yz-danger);
}
.sv-del:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
