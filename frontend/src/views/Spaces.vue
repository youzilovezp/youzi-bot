<template>
  <!-- 空间（复刻板栗看板的「我的团队」）。
       仅管理员可见：非管理员不渲染管理界面、也不发管理员接口（避免无意义的 403）。
       真正的门禁在后端 /api/spaces，这里只是不给空界面。 -->
  <div class="spaces-page">
    <div v-if="!isAdmin" class="notice-banner" role="status">
      <span>只有管理员能看空间。当前账号（{{ meName }}）没有这个权限。</span>
    </div>

    <template v-else>
      <header class="pm-page-head">
        <div class="pm-page-head-main">
          <h2 id="page-title">空间</h2>
          <p class="pm-page-sub">
            空间用来给项目分组并管理成员。项目负责人由<span class="spaces-em">空间创建者</span>关联（创建者不一定是管理员）。
          </p>
        </div>
        <div class="pm-page-actions">
          <n-button size="small" :loading="loading" @click="reload">刷新</n-button>
        </div>
      </header>

      <div class="pm-panel spaces-create-card">
        <div class="spaces-create">
          <label for="space-new-name" class="spaces-label">新空间名称</label>
          <n-input
            :input-props="{ id: 'space-new-name', 'aria-required': 'true' }"
            v-model:value="newName"
            size="small"
            class="bl-space-new"
            placeholder="例如：后端平台组"
            :disabled="creating"
            @keyup.enter="create"
          />
          <n-button
            size="small"
            type="primary"
            :loading="creating"
            :disabled="!newName.trim() || creating"
            @click="create"
          >
            新建空间
          </n-button>
          <p v-if="createError" class="spaces-error" role="alert">{{ createError }}</p>
        </div>
      </div>

      <div class="spaces-body">
        <div v-if="error" class="error-banner" role="alert">
          <span>加载失败：{{ errorText(error) }}</span>
          <n-button size="small" @click="reload">重试</n-button>
        </div>

        <div v-else-if="loading && !spaces.length" class="bl-skeleton" aria-busy="true" role="status">
          <span class="sr-only">正在加载空间…</span>
          <div v-for="i in 2" :key="i" class="bl-skeleton-card" aria-hidden="true">
            <span class="bl-skeleton-line bl-skeleton-line--title"></span>
            <span class="bl-skeleton-line"></span>
          </div>
        </div>

        <EmptyState
          v-else-if="!spaces.length"
          title="还没有空间"
          description="在上方输入名字建一个空间，再把项目挪进来。"
        />

        <div v-else class="bl-space-list" :aria-busy="acting ? 'true' : undefined">
          <section v-for="sp in spaces" :key="sp.id" class="bl-card bl-space" :aria-label="`空间：${sp.name}`">
            <div class="bl-space-head">
              <template v-if="renamingId === sp.id">
                <label class="sr-only" :for="`rename-${sp.id}`">空间新名称</label>
                <n-input
                  :input-props="{ id: `rename-${sp.id}`, 'aria-required': 'true' }"
                  v-model:value="renameText"
                  size="small"
                  class="bl-space-rename"
                  placeholder="空间名称"
                  @keyup.enter="submitRename(sp)"
                  @keydown.esc="cancelRename"
                />
                <n-button
                  size="small"
                  quaternary
                  type="primary"
                  :disabled="!renameText.trim() || renameText.trim() === sp.name || acting"
                  :loading="acting && actingKey === `rename:${sp.id}`"
                  @click="submitRename(sp)"
                >
                  保存
                </n-button>
                <n-button size="small" quaternary :disabled="acting" @click="cancelRename">取消</n-button>
                <p v-if="renameError" class="spaces-error spaces-error-line" role="alert">
                  {{ renameError }}
                </p>
              </template>
              <template v-else>
                <h3 class="bl-ov-name">{{ sp.name }}</h3>
                <span class="bl-hint">
                  创建者 {{ sp.creator_name || '—' }} · {{ sp.members.length }} 人 ·
                  {{ sp.projects.length }} 个项目
                </span>
                <span class="bl-head-spacer"></span>
                <n-button size="small" quaternary :disabled="acting" @click="startRename(sp)">改名</n-button>
                <n-button
                  size="small"
                  quaternary
                  type="error"
                  :disabled="sp.projects.length > 0 || acting"
                  :title="sp.projects.length ? '先把空间里的项目挪走再删' : '删掉这个空空间'"
                  @click="removeSpace(sp)"
                >
                  删除空间
                </n-button>
              </template>
            </div>

            <!-- 成员：创建者移不出去（负责人由创建者关联） -->
            <div class="bl-field">
              <span class="bl-label">成员</span>
              <div class="bl-member-row">
                <span v-for="m in sp.members" :key="m.id" class="bl-member-chip">
                  <span class="bl-owner-face bl-owner-face--sm" aria-hidden="true">
                    {{ m.name.slice(0, 1) }}
                  </span>
                  <span class="bl-chip-text">{{ m.name }}</span>
                  <span class="bl-chip-role">
                    {{ roleLabel(m.role) }}{{ m.is_admin ? ' · 管理员' : '' }}{{ m.is_creator ? ' · 创建者' : '' }}
                  </span>
                  <button
                    v-if="!m.is_creator"
                    type="button"
                    class="bl-chip-x"
                    :disabled="acting"
                    :aria-label="`把 ${m.name} 移出空间`"
                    :title="`把 ${m.name} 移出空间`"
                    @click="removeMember(sp, m)"
                  >
                    <svg viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
                      <path d="M3 3l6 6M9 3 3 9" />
                    </svg>
                  </button>
                </span>
                <n-select
                  :value="null"
                  size="small"
                  class="bl-add-select"
                  placeholder="添加成员"
                  aria-label="添加成员"
                  :disabled="acting"
                  :options="memberOptions(sp)"
                  @update:value="(uid) => addMember(sp, uid)"
                />
              </div>
            </div>

            <!-- 空间里的项目：可以挪走；也可以把别处的项目挪进来 -->
            <div class="bl-field">
              <span class="bl-label">空间里的项目</span>
              <p v-if="!sp.projects.length" class="bl-hint">这个空间还没有项目。</p>
              <ul v-else class="bl-space-boards">
                <li v-for="p in sp.projects" :key="p.id" class="bl-space-board-row">
                  <router-link class="bl-task-title bl-space-board-title" :to="`/projects/${p.id}`">
                    {{ p.name }}
                  </router-link>
                  <div class="bl-space-board-meta">
                    <span class="bl-hint" title="负责人手工标注的进度表态">看板状态</span>
                    <n-select
                      v-if="p.can_set_status"
                      size="small"
                      class="bl-space-status-select"
                      :value="p.board_status"
                      :options="boardStatusOptions"
                      aria-label="看板状态（人工维护）"
                      :disabled="acting"
                      @update:value="(s) => changeBoardStatus(p, s)"
                    />
                    <span v-else class="bl-status" :class="boardStatusClass(p.board_status)">
                      {{ p.board_status }}
                    </span>
                    <span class="bl-hint" title="按验收轮次自动计算，不可手工修改">阶段</span>
                    <span class="stage-pill" :class="`stage-pill--${p.stage}`" title="按验收轮次自动计算，不可手工修改">
                      <i class="pm-dot" aria-hidden="true" />{{ p.stage || '研发中' }}
                    </span>
                    <span class="bl-hint">负责人</span>
                    <n-select
                      v-if="p.can_set_owner"
                      size="small"
                      class="bl-space-owner-select"
                      :value="p.pm_id"
                      :options="ownerSelectOptions(p)"
                      aria-label="项目负责人"
                      placeholder="默认是你自己"
                      :disabled="acting"
                      @update:value="(uid) => changeProjectOwner(p, uid)"
                    />
                    <span v-else class="bl-hint">{{ p.pm_name || '未指定' }}</span>
                  </div>
                  <span class="bl-head-spacer"></span>
                  <n-button
                    size="small"
                    quaternary
                    :disabled="acting"
                    @click="moveProjectOut(sp, p)"
                  >
                    移出空间
                  </n-button>
                </li>
              </ul>
              <n-select
                :value="null"
                size="small"
                class="bl-add-select bl-add-select--wide"
                placeholder="把项目挪进这个空间"
                aria-label="把项目挪进这个空间"
                :disabled="acting"
                :options="projectOptions(sp)"
                @update:value="(pid) => moveProject({ id: pid }, sp.id)"
              />
            </div>
          </section>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api/index.js'
import { currentUser } from '../auth.js'
import { confirm, errorText, notify } from '../feedback.js'
import { roleName as roleLabel } from '../terms.js'
import { BOARD_STATUSES, boardStatusClass } from '../boardStatus.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import EmptyState from '../components/EmptyState.vue'

const isAdmin = computed(
  () => Boolean(currentUser.value?.is_admin) || currentUser.value?.role === 'lead'
)
const meName = computed(() => currentUser.value?.name || '未登录')

const spacesList = useAsyncList((signal) => api.spaces({ signal }))
const usersList = useAsyncList((signal) => api.adminUsers({ signal }))
const projectsList = useAsyncList((signal) => api.projects({ signal }))

const spaces = computed(() => spacesList.data.value || [])
const users = computed(() => usersList.data.value || [])
const projects = computed(() => projectsList.data.value || [])

const loading = computed(
  () => spacesList.loading.value || usersList.loading.value || projectsList.loading.value
)
const error = computed(() => spacesList.error.value || null)

const newName = ref('')
const createError = ref('')
const creating = ref(false)
const renameError = ref('')
const renamingId = ref(null)
const renameText = ref('')
const acting = ref(false)
const actingKey = ref('')

function reload() {
  if (!isAdmin.value) return
  spacesList.run()
  usersList.run()
  projectsList.run()
}
onMounted(reload)

/** 所有变更走同一条在途锁：操作期间禁用整页按钮，防连点重复提交 */
async function run(key, fn, okText) {
  if (acting.value) return false
  acting.value = true
  actingKey.value = key
  try {
    await fn()
    if (okText) notify.success(okText)
    reload()
    return true
  } catch (e) {
    notify.error(e)
    return false
  } finally {
    acting.value = false
    actingKey.value = ''
  }
}

async function create() {
  const name = newName.value.trim()
  if (!name || creating.value) return
  createError.value = ''
  creating.value = true
  try {
    await api.createSpace({ name })
    newName.value = ''
    notify.success(`空间「${name}」已创建`)
    reload()
  } catch (e) {
    createError.value = errorText(e)
  } finally {
    creating.value = false
  }
}

function startRename(sp) {
  renamingId.value = sp.id
  renameText.value = sp.name
  renameError.value = ''
}
function cancelRename() {
  if (acting.value) return
  renamingId.value = null
  renameText.value = ''
  renameError.value = ''
}
async function submitRename(sp) {
  const name = renameText.value.trim()
  if (!name) {
    renameError.value = '空间名称不能为空'
    return
  }
  renameError.value = ''
  const ok = await run(`rename:${sp.id}`, () => api.renameSpace(sp.id, name), '空间已改名')
  if (ok) cancelRename()
}

async function removeSpace(sp) {
  const ok = await confirm({
    title: `删除空间「${sp.name}」？`,
    content: '只删除这个空空间，不会删掉任何项目。此操作会留审计记录。',
    positiveText: '删除空间',
    type: 'error',
  })
  if (!ok) return
  await run(`delete:${sp.id}`, () => api.deleteSpace(sp.id), `空间「${sp.name}」已删除`)
}

function addMember(sp, userId) {
  if (!userId) return
  run(`add-member:${sp.id}`, () => api.addSpaceMember(sp.id, userId), '成员已加入空间')
}

async function removeMember(sp, m) {
  const ok = await confirm({
    title: `把 ${m.name} 移出「${sp.name}」？`,
    content: '他所在的工单和项目不会被删；之后他仍可能因在项目里任职而看到这个空间里的项目。',
    positiveText: '移出空间',
    type: 'warning',
  })
  if (!ok) return
  run(`rm-member:${sp.id}`, () => api.removeSpaceMember(sp.id, m.id), `已把 ${m.name} 移出空间`)
}

async function moveProjectOut(sp, p) {
  const ok = await confirm({
    title: `把「${p.name}」移出「${sp.name}」？`,
    content: '项目与里面的工单都保留，只是不再归到这个空间下（概览里显示「未归属空间」）。',
    positiveText: '移出空间',
    type: 'warning',
  })
  if (!ok) return
  moveProject(p, null)
}

function moveProject(p, spaceId) {
  if (!p?.id) return
  run(
    `move-proj:${p.id}`,
    () => api.setProjectSpace(p.id, spaceId),
    spaceId ? '项目已挪进这个空间' : '项目已移出空间'
  )
}

const boardStatusOptions = BOARD_STATUSES.map((s) => ({ label: s, value: s }))

function changeBoardStatus(p, status) {
  if (!p?.id || !status || status === p.board_status) return
  run(`board-status:${p.id}`, () => api.setBoardStatus(p.id, status), `看板状态已改为「${status}」`)
}

function ownerSelectOptions(p) {
  const opts = users.value
    .filter((u) => u.active !== false)
    .map((u) => ({ label: u.name, value: u.id }))
  if (p.pm_id && !opts.some((o) => o.value === p.pm_id)) {
    opts.unshift({ label: p.pm_name || p.pm_id, value: p.pm_id })
  }
  return opts
}

function changeProjectOwner(p, uid) {
  if (!p?.id || uid === p.pm_id) return
  run(
    `project-owner:${p.id}`,
    () => api.setBoardOwner(p.id, uid || null),
    '负责人已更新'
  )
}

/** 候选人 = 启用的人里不在这个空间的 */
function memberOptions(sp) {
  const inSpace = new Set(sp.members.map((m) => m.id))
  return users.value
    .filter((u) => u.active !== false && !inSpace.has(u.id))
    .map((u) => ({ label: `${u.name}（${roleLabel(u.role)}）`, value: u.id }))
}

/** 可挪进这个空间的项目 = 当前不在这个空间里的那些 */
function projectOptions(sp) {
  return projects.value
    .filter((p) => p.space_id !== sp.id)
    .map((p) => ({
      label: p.space_name ? `${p.name}（现在在「${p.space_name}」）` : p.name,
      value: p.id,
    }))
}
</script>

<style scoped>
.bl-space-board-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-6, 6px);
  min-width: 0;
}
.bl-space-status-select {
  width: 118px;
}
.bl-space-owner-select {
  width: 136px;
}
.spaces-create-card {
  padding: var(--pm-gap-12) var(--pm-gap-16);
  margin-bottom: var(--pm-gap-16);
}
.spaces-body {
  margin-top: var(--pm-gap-4);
}
.spaces-em {
  color: var(--pm-ink);
  font-weight: 600;
}
.spaces-create {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--pm-gap-8);
}
.spaces-label {
  font-size: var(--pm-text-sm);
  color: var(--pm-ink-soft);
}
.bl-space-new {
  width: 16rem;
  max-width: 100%;
}
.spaces-error {
  margin: 0;
  flex-basis: 100%;
  color: var(--pm-tag-error-fg);
  font-size: var(--pm-text-caption);
}
.spaces-error-line {
  margin-top: var(--pm-gap-4);
}
.bl-space-list {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-12);
}
.bl-space {
  gap: var(--pm-gap-12);
  padding: var(--pm-gap-16);
}
.bl-space-head {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  flex-wrap: wrap;
}
.bl-space-rename {
  width: 16rem;
  max-width: 100%;
}
.bl-member-row {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-8);
  flex-wrap: wrap;
}
.bl-member-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--pm-gap-6);
  min-height: 28px;
  padding: 0 var(--pm-gap-6) 0 var(--pm-gap-8);
  border-radius: 999px;
  background: var(--bl-col-bg);
  font-size: var(--pm-text-sm);
  color: var(--bl-ink);
}
.bl-owner-face--sm {
  width: 1.25rem;
  height: 1.25rem;
  font-size: var(--pm-text-micro);
}
.bl-chip-role {
  color: var(--bl-ink-soft);
  font-size: var(--pm-text-caption);
}
.bl-chip-x {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  margin: 0 -2px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--bl-ink-soft);
  cursor: pointer;
}
.bl-chip-x:hover:not(:disabled) {
  background: var(--bl-danger-soft);
  color: var(--bl-danger);
}
.bl-chip-x:focus-visible {
  outline: 2px solid var(--bl-ring);
  outline-offset: 1px;
  color: var(--bl-danger);
}
.bl-chip-x:disabled {
  opacity: 0.5;
  cursor: default;
}
.bl-add-select {
  width: 14rem;
}
.bl-add-select--wide {
  width: 18rem;
  max-width: 100%;
}
.bl-space-boards {
  list-style: none;
  margin: 0 0 var(--pm-gap-8);
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-6);
}
.bl-space-board-row {
  display: flex;
  align-items: center;
  gap: var(--pm-gap-10);
  flex-wrap: wrap;
  padding: var(--pm-gap-4) var(--pm-gap-10);
  border-radius: var(--pm-radius);
  background: var(--bl-col-bg);
  font-size: var(--pm-text-sm);
}
.bl-space-board-title {
  min-width: 8rem;
}
.bl-skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-12);
}
.bl-skeleton-card {
  display: flex;
  flex-direction: column;
  gap: var(--pm-gap-10);
  padding: var(--pm-gap-16);
  background: var(--bl-surface);
  border: 1px solid var(--bl-line);
  border-radius: var(--pm-radius-lg);
}
.bl-skeleton-line {
  display: block;
  width: 60%;
  height: 0.875rem;
  border-radius: var(--pm-radius);
  background: var(--bl-col-bg);
}
.bl-skeleton-line--title {
  width: 30%;
  height: 1.125rem;
}
</style>
