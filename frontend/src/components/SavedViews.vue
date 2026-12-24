<template>
  <!-- 保存视图：把「当前筛选」存成名字，下次一键回到同一批卡片。
       视图内容就是一组筛选参数（config），存在后端 saved_views 表。
       私有视图只有自己看得到；共享视图给同项目成员看（后端按 shared 过滤）。 -->
  <div class="sv-wrap">
    <n-popover trigger="click" placement="bottom-start" @update:show="onShow">
      <template #trigger>
        <n-button size="small" quaternary class="sv-trigger">
          保存视图
          <span v-if="views.length" class="tabular-nums sv-badge">{{ views.length }}</span>
        </n-button>
      </template>

      <div class="sv-panel">
        <div v-if="loadError" class="error-banner sv-error" role="alert">
          <span>加载失败：{{ errorText(loadError) }}</span>
          <n-button size="small" @click="load">重试</n-button>
        </div>

        <!-- 保存当前 -->
        <div class="sv-save">
          <n-input
            v-model:value="newName"
            size="small"
            placeholder="给这组筛选起个名"
            maxlength="120"
            class="sv-name"
            aria-label="保存视图名称"
            @keyup.enter="saveCurrent"
          />
          <n-checkbox v-model:checked="newShared" size="small">共享给成员</n-checkbox>
          <n-button
            size="small"
            type="primary"
            :loading="saving"
            :disabled="!newName.trim()"
            @click="saveCurrent"
          >
            保存
          </n-button>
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
              ×
            </button>
          </li>
        </ul>
      </div>
    </n-popover>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api/index.js'
import { currentUser } from '../auth.js'
import { errorText, notify } from '../feedback.js'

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
function onShow(show) {
  if (show) load()
}

onMounted(load)
</script>

<style scoped>
.sv-wrap {
  display: inline-flex;
}
.sv-trigger {
  gap: var(--pm-gap-4);
}
.sv-badge {
  display: inline-block;
  min-width: 1.1em;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--pm-line);
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.sv-panel {
  width: min(340px, 78vw);
  padding: var(--pm-gap-4) 2px;
}
.sv-save {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
  padding-bottom: var(--pm-gap-10);
  margin-bottom: var(--pm-gap-8);
  border-bottom: 1px solid var(--pm-line);
}
.sv-name {
  flex: 1 1 8rem;
  min-width: 0;
}
.sv-error {
  margin-bottom: var(--pm-gap-8);
}
.sv-empty {
  padding: var(--pm-gap-12) 0;
  color: var(--pm-ink-ghost);
  font-size: var(--pm-text-caption);
}
.sv-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 260px;
  overflow-y: auto;
}
.sv-item {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-6);
  padding: var(--pm-gap-6) var(--pm-gap-4);
  border-radius: var(--pm-radius);
}
.sv-item:hover {
  background: var(--pm-ground);
}
.sv-apply {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 2px 4px;
  background: none;
  border: 0;
  border-radius: 3px;
  cursor: pointer;
  text-align: left;
  font: inherit;
  color: inherit;
}
.sv-apply:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 2px;
}
.sv-item-name {
  font-size: var(--pm-text-body);
  color: var(--pm-ink);
}
.sv-item-desc {
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-ghost);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}
.sv-item-tags {
  display: inline-flex;
  gap: var(--pm-gap-4);
  flex: none;
}
.sv-tag {
  padding: 1px 6px;
  border: 1px solid var(--pm-line);
  border-radius: 4px;
  font-size: var(--pm-text-caption);
  color: var(--pm-ink-soft);
}
.sv-tag--mine {
  color: var(--pm-accent);
  border-color: var(--pm-accent);
}
.sv-del {
  flex: none;
  width: 22px;
  height: 22px;
  border: 0;
  border-radius: 3px;
  background: none;
  color: var(--pm-ink-ghost);
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
}
.sv-del:hover {
  background: var(--pm-danger-soft, #fdecea);
  color: var(--pm-danger, #d03050);
}
.sv-del:focus-visible {
  outline: 2px solid var(--pm-accent);
  outline-offset: 1px;
}
</style>
