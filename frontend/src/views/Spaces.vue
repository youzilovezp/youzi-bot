<template>
  <!-- 空间管理（复刻板栗看板的「我的团队」）。
       仅管理员可见：非管理员连页面都不渲染，直接给一句说明（和 /users 一致）。
       真正的门禁在后端 /api/spaces，这里只是不给空界面。 -->
  <div class="bl-page">
    <div v-if="!isAdmin" class="retry-bar" role="alert">
      <span>只有管理员能看空间管理。当前账号（{{ meName }}）没有这个权限。</span>
    </div>

    <template v-else>
      <header class="bl-head">
        <div class="bl-head-top">
          <h2 id="page-title" class="bl-title">空间管理</h2>
          <span class="bl-head-spacer"></span>
          <n-button size="small" :loading="loading" @click="reload">刷新</n-button>
        </div>
        <p class="bl-ov-sub">
          空间 = 一组看板 + 一组人。看板概览里的「所属空间」就是这里建的；
          看板的负责人由<span class="bl-em">空间创建者</span>关联 ——
          创建者不一定是管理员，但他是这个空间的主人。
        </p>
        <div class="bl-filters">
          <n-input
            v-model:value="newName"
            size="small"
            class="bl-search"
            placeholder="新空间名称"
            aria-label="新空间名称"
            @keyup.enter="create"
          />
          <n-button size="small" type="primary" :disabled="!newName.trim()" @click="create">
            新建空间
          </n-button>
        </div>
      </header>

      <div class="bl-body">
        <div v-if="error" class="bl-error" role="alert">
          <span>加载失败：{{ errorText(error) }}</span>
          <n-button size="small" @click="reload">重试</n-button>
        </div>

        <p v-else-if="loading && !spaces.length" class="bl-state">正在加载空间…</p>

        <p v-else-if="!spaces.length" class="bl-state">
          还没有空间。上面输入名字建一个，再把看板挪进来。
        </p>

        <div v-else class="bl-space-list">
          <section v-for="sp in spaces" :key="sp.id" class="bl-card bl-space">
            <div class="bl-space-head">
              <template v-if="renamingId === sp.id">
                <n-input
                  v-model:value="renameText"
                  size="small"
                  class="bl-space-rename"
                  aria-label="空间新名称"
                  @keyup.enter="submitRename(sp)"
                />
                <n-button size="small" type="primary" @click="submitRename(sp)">保存</n-button>
                <n-button size="small" quaternary @click="cancelRename">取消</n-button>
              </template>
              <template v-else>
                <h3 class="bl-ov-name">{{ sp.name }}</h3>
                <span class="bl-hint">
                  创建者 {{ sp.creator_name || '—' }} · {{ sp.members.length }} 人 ·
                  {{ sp.projects.length }} 个看板
                </span>
                <span class="bl-head-spacer"></span>
                <n-button size="small" quaternary @click="startRename(sp)">改名</n-button>
                <n-button
                  size="small"
                  quaternary
                  type="error"
                  :disabled="sp.projects.length > 0"
                  :title="sp.projects.length ? '先把空间里的看板挪走再删' : '删掉这个空空间'"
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
                  <span class="bl-owner-face" aria-hidden="true">{{ m.name.slice(0, 1) }}</span>
                  {{ m.name }}
                  <span class="bl-hint">{{ roleLabel(m.role) }}{{ m.is_admin ? ' · 管理员' : '' }}</span>
                  <button
                    v-if="!m.is_creator"
                    type="button"
                    class="bl-chip-x"
                    :aria-label="`把 ${m.name} 移出空间`"
                    @click="removeMember(sp, m)"
                  >
                    ×
                  </button>
                </span>
                <n-select
                  :value="null"
                  size="small"
                  class="bl-add-select"
                  placeholder="添加成员"
                  aria-label="添加成员"
                  :options="memberOptions(sp)"
                  @update:value="(uid) => addMember(sp, uid)"
                />
              </div>
            </div>

            <!-- 空间里的看板：可以挪走；也可以把别处的看板挪进来 -->
            <div class="bl-field">
              <span class="bl-label">空间里的看板</span>
              <p v-if="!sp.projects.length" class="bl-hint">这个空间还没有看板。</p>
              <ul v-else class="bl-space-boards">
                <li v-for="p in sp.projects" :key="p.id" class="bl-space-board-row">
                  <router-link class="bl-task-title" :to="`/projects/${p.id}`">
                    {{ p.name }}
                  </router-link>
                  <span class="bl-status" :class="boardStatusClass(p.board_status)">
                    {{ p.board_status }}
                  </span>
                  <span class="bl-hint">负责人 {{ p.pm_name || '未指定' }}</span>
                  <span class="bl-head-spacer"></span>
                  <n-button size="small" quaternary @click="moveProject(p, null)">
                    移出空间
                  </n-button>
                </li>
              </ul>
              <n-select
                :value="null"
                size="small"
                class="bl-add-select"
                placeholder="把看板挪进这个空间"
                aria-label="把看板挪进这个空间"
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
import { errorText, notify } from '../feedback.js'
import { roleName as roleLabel } from '../terms.js'
import { boardStatusClass } from '../boardStatus.js'
import { useAsyncList } from '../composables/useAsyncList.js'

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
const renamingId = ref(null)
const renameText = ref('')

function reload() {
  spacesList.run()
  usersList.run()
  projectsList.run()
}
onMounted(reload)

/** 空间里已经有的一屏就写死在这里；增删之后整列表重取，不做局部拼 */
async function run(fn, okText) {
  try {
    await fn()
    if (okText) notify.success(okText)
    reload()
  } catch (e) {
    notify.error(e)
  }
}

function create() {
  const name = newName.value.trim()
  if (!name) return
  run(async () => {
    await api.createSpace({ name })
    newName.value = ''
  }, `空间「${name}」已创建`)
}

function startRename(sp) {
  renamingId.value = sp.id
  renameText.value = sp.name
}
function cancelRename() {
  renamingId.value = null
  renameText.value = ''
}
function submitRename(sp) {
  const name = renameText.value.trim()
  if (!name) return
  run(async () => {
    await api.renameSpace(sp.id, name)
    cancelRename()
  }, '空间已改名')
}

function removeSpace(sp) {
  run(() => api.deleteSpace(sp.id), `空间「${sp.name}」已删除`)
}

function addMember(sp, userId) {
  if (!userId) return
  run(() => api.addSpaceMember(sp.id, userId), '成员已加入空间')
}

function removeMember(sp, m) {
  run(() => api.removeSpaceMember(sp.id, m.id), `已把 ${m.name} 移出空间`)
}

function moveProject(p, spaceId) {
  if (!p?.id) return
  run(
    () => api.setProjectSpace(p.id, spaceId),
    spaceId ? '看板已挪进这个空间' : '看板已移出空间'
  )
}

/** 候选人 = 启用的人里不在这个空间的 */
function memberOptions(sp) {
  const inSpace = new Set(sp.members.map((m) => m.id))
  return users.value
    .filter((u) => u.active !== false && !inSpace.has(u.id))
    .map((u) => ({ label: `${u.name}（${roleLabel(u.role)}）`, value: u.id }))
}

/** 可挪进这个空间的看板 = 当前不在这个空间里的项目 */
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
.bl-space-list {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.bl-space {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 0.875rem 1rem;
}
.bl-space-head {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.bl-space-rename {
  max-width: 16rem;
}
.bl-em {
  color: var(--bl-ink);
  font-weight: 600;
}
.bl-member-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.bl-member-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  padding: 0.125rem 0.5rem;
  border-radius: 999px;
  background: var(--bl-col-bg);
  font-size: 0.8125rem;
  color: var(--bl-ink);
}
.bl-chip-x {
  border: 0;
  background: transparent;
  color: var(--bl-ink-ghost);
  font-size: 0.875rem;
  line-height: 1;
  padding: 0 0.125rem;
  cursor: pointer;
}
.bl-chip-x:hover,
.bl-chip-x:focus-visible {
  color: var(--bl-danger);
}
.bl-add-select {
  width: 14rem;
}
.bl-space-boards {
  list-style: none;
  margin: 0 0 0.5rem;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}
.bl-space-board-row {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  flex-wrap: wrap;
  padding: 0.375rem 0.5rem;
  border-radius: 0.375rem;
  background: var(--bl-col-bg);
  font-size: 0.8125rem;
}
</style>
