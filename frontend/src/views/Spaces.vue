<template>
  <!-- 空间（复刻板栗看板的「我的团队」）。
       产品是**只读可见**：能看到有哪些空间、里面有哪些项目与成员，
       但改不动 —— 加人、删空间、改归属仍然只有管理员能做（后端也这么判）。
       真正的门禁在后端 /api/spaces 的写接口，这里只是不给不该有的界面。 -->
  <div>
    <div v-if="!canView" class="yz-banner yz-banner--info" role="status">
      <span>只有产品和管理员能看空间。当前账号（{{ meName }}）没有这个权限。</span>
    </div>

    <template v-else>
      <header class="yz-page-head">
        <div class="yz-page-head__main">
          <h2 id="page-title" class="yz-page-head__title">空间</h2>
          <p class="yz-page-head__sub">
            空间用来给项目分组并管理成员。项目负责人由<span class="spaces-em">空间创建者</span>关联（创建者不一定是管理员）。
          </p>
        </div>
        <div class="yz-page-head__actions">
          <YzButton :loading="loading" @click="reload">刷新</YzButton>
        </div>
      </header>

      <!-- 只读提示：产品看得见但改不动，说清楚免得以为是自己坏了 -->
      <p v-if="!isAdmin" class="yz-banner yz-banner--info" role="status">
        <span>你对空间是只读的：能看到空间、成员和项目，但加人、删空间、改归属只有管理员能做。</span>
      </p>

      <div v-if="isAdmin" class="yz-card spaces-create-card">
        <div class="spaces-create">
          <label for="space-new-name" class="spaces-label">新空间名称</label>
          <div class="bl-space-new">
            <YzInput
              id="space-new-name"
              v-model="newName"
              aria-required="true"
              placeholder="例如：后端平台组"
              :disabled="creating"
              @keyup.enter="create"
            />
          </div>
          <YzButton
            variant="primary"
            :loading="creating"
            :disabled="!newName.trim() || creating"
            @click="create"
          >
            新建空间
          </YzButton>
          <p v-if="createError" class="spaces-error" role="alert">{{ createError }}</p>
        </div>
      </div>

      <div class="spaces-body">
        <div v-if="error" class="yz-banner yz-banner--error" role="alert">
          <span>加载失败：{{ errorText(error) }}</span>
          <YzButton size="sm" @click="reload">重试</YzButton>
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
          :description="isAdmin ? '在上方输入名字建一个空间，再把项目挪进来。' : '还没有任何空间。建空间需要管理员权限。'"
        />

        <div v-else class="bl-space-list" :aria-busy="acting ? 'true' : undefined">
          <SpaceCard
            v-for="sp in spaces"
            :key="sp.id"
            :space="sp"
            :is-admin="isAdmin"
            :users="users"
            :projects="projects"
            :acting="acting"
            :acting-key="actingKey"
            :renaming-id="renamingId"
            :rename-text="renameText"
            :rename-error="renameError"
            @update:rename-text="renameText = $event"
            @start-rename="startRename"
            @cancel-rename="cancelRename"
            @submit-rename="submitRename"
            @remove-space="removeSpace"
            @add-member="addMember"
            @remove-member="removeMember"
            @move-out="moveProjectOut"
            @move-in="moveProject"
            @change-owner="changeProjectOwner"
          />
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
import { canSeeSpaces } from '../menuMatrix.js'
import { useAsyncList } from '../composables/useAsyncList.js'
import EmptyState from '../components/EmptyState.vue'
import YzButton from '../components/ui/YzButton.vue'
import YzInput from '../components/ui/YzInput.vue'
import SpaceCard from './admin/SpaceCard.vue'

const isAdmin = computed(
  () => Boolean(currentUser.value?.is_admin) || currentUser.value?.role === 'admin'
)
/** 产品只读可见空间；其他角色看不到（后端 GET /api/spaces 也这么判）。 */
const canView = computed(() =>
  canSeeSpaces(currentUser.value?.role, Boolean(currentUser.value?.is_admin))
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
  if (!canView.value) return
  spacesList.run()
  // 人员列表与项目列表只用来填「加成员」「挪项目」的下拉框 ——
  // 产品是只读的，这两个下拉框不渲染，就不去拉（省一次无意义的请求）。
  if (isAdmin.value) {
    usersList.run()
    projectsList.run()
  }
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
    type: 'danger',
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

function changeProjectOwner(p, uid) {
  if (!p?.id || uid === p.pm_id) return
  run(
    `project-owner:${p.id}`,
    () => api.setBoardOwner(p.id, uid || null),
    '负责人已更新'
  )
}
</script>

<style scoped>
.spaces-create-card {
  padding: 0.75rem 1rem;
  margin-bottom: 1rem;
}
.spaces-body {
  margin-top: 0.25rem;
}
.spaces-em {
  color: var(--yz-ink);
  font-weight: 600;
}
.spaces-create {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.spaces-label {
  font-size: var(--yz-text-sm);
  color: var(--yz-ink-soft);
}
/* 宽度挂在包裹层：YzInput 的根是 yz-field 之外的 div，class 落不到输入框上 */
.bl-space-new {
  width: 16rem;
  max-width: 100%;
}
.spaces-error {
  margin: 0;
  flex-basis: 100%;
  color: var(--yz-danger-strong);
  font-size: var(--yz-text-caption);
}
.bl-space-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.bl-skeleton {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.bl-skeleton-card {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
  padding: 1rem;
  background: var(--yz-card);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
}
.bl-skeleton-line {
  display: block;
  width: 60%;
  height: 0.875rem;
  border-radius: var(--yz-radius-control);
  background: var(--yz-well);
}
.bl-skeleton-line--title {
  width: 30%;
  height: 1.125rem;
}
</style>
