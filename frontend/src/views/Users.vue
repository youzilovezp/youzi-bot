<template>
  <div>
    <div v-if="!isAdmin" class="yz-banner yz-banner--info" role="status">
      <span>只有管理员能管理人员。当前账号（{{ meName }}）没有这个权限。</span>
    </div>

    <template v-else>
      <header class="yz-page-head">
        <div class="yz-page-head__main">
          <h2 id="page-title" class="yz-page-head__title">人员</h2>
          <p class="yz-page-head__sub">
            管理员可新建账号、调整角色、停用或启用账号、重置密码。
          </p>
          <!-- 权限类说明是「首次进入即知」的那一类：管理员进来也要知道自己管的是全局台账，
               不是某个项目的人。非管理员看的是上面那条横幅（更直接的「你没这个权限」）。 -->
          <p class="yz-note users-perm-note">只有管理员能管这里；管理员的任何改动都会记进审计。</p>
        </div>
        <div class="yz-page-head__actions">
          <YzCheckbox v-model:checked="showInactive" aria-label="显示已停用">显示已停用</YzCheckbox>
          <YzButton :loading="loading" @click="reload">刷新</YzButton>
          <YzButton variant="primary" @click="createOpen = true">新建账号</YzButton>
        </div>
      </header>

      <div v-if="loadError" class="yz-banner yz-banner--error" role="alert">
        <span>加载失败：{{ errorText(loadError) }}</span>
        <YzButton size="sm" @click="reload">重试</YzButton>
      </div>

      <div class="yz-table-panel">
        <vxe-table
          ref="usersTable"
          show-overflow="title"
          :data="rows"
          :height="tableHeight"
          :empty-text="emptyText"
        >
          <template #empty>
            <EmptyState
              :title="loading ? '正在加载人员…' : loadError ? '加载失败' : '还没有成员'"
              :description="loading ? '' : loadError ? '点上方「重试」重新加载。' : '点右上角「新建账号」添加第一个。'"
            />
          </template>
          <vxe-column field="name" title="姓名" min-width="132">
            <template #default="{ row }">
              <span class="user-person">
                <span class="user-avatar" aria-hidden="true">{{ userInitial(row.name) }}</span>
                <span class="user-cell-main">{{ row.name }}</span>
              </span>
            </template>
          </vxe-column>
          <vxe-column field="username" title="账号" min-width="118">
            <template #default="{ row }">
              <span class="yz-mono">{{ row.username }}</span>
            </template>
          </vxe-column>
          <vxe-column field="role" title="角色" width="92">
            <template #default="{ row }">
              <span class="yz-pill yz-pill--plain">{{ roleLabel(row.role) }}</span>
            </template>
          </vxe-column>

          <!-- 管理员是独立标记：任何角色成员都可以被设为管理员（role 仍是他的流程角色） -->
          <vxe-column field="is_admin" title="管理员" width="88">
            <template #default="{ row }">
              <span v-if="isAdminRow(row)" class="user-state user-state--on">
                <i class="yz-dot" aria-hidden="true" />
                是
              </span>
              <span v-else class="yz-note yz-note--inline">—</span>
            </template>
          </vxe-column>
          <vxe-column field="team" title="团队" width="104">
            <template #default="{ row }">
              <span v-if="row.team">{{ row.team }}</span>
              <span v-else class="yz-note yz-note--inline">—</span>
            </template>
          </vxe-column>
          <vxe-column field="feishu_open_id" title="飞书" width="104">
            <template #header>
              <span class="user-feishu-head" title="成员的飞书账号绑定状态：绑定了才能用飞书登录">
                <FeishuMark :size="13" />
                飞书
              </span>
            </template>
            <template #default="{ row }">
              <span
                v-if="row.feishu_open_id"
                class="user-state user-state--on"
                :title="`已绑定 ${row.feishu_open_id}`"
              >
                <i class="yz-dot" aria-hidden="true" />
                已绑定
              </span>
              <span
                v-else
                class="user-state user-state--off"
                title="没绑飞书账号，只能用账号密码登录"
              >
                <i class="yz-dot" aria-hidden="true" />
                未绑定
              </span>
            </template>
          </vxe-column>
          <vxe-column field="active" title="状态" width="86">
            <template #default="{ row }">
              <span class="user-state" :class="row.active ? 'user-state--on' : 'user-state--off'">
                <i class="yz-dot" aria-hidden="true" />
                {{ row.active ? '启用' : '停用' }}
              </span>
            </template>
          </vxe-column>
          <vxe-column title="操作" width="326">
            <template #default="{ row }">
              <div class="action-cell yz-action-cell">
                <YzButton variant="ghost" @click="openEdit(row)">改信息</YzButton>
                <YzButton
                  v-if="!isAdminRow(row)"
                  variant="ghost"
                  :disabled="!row.active"
                  :title="row.active ? '设为管理员：能管人员和空间' : '停用的账号不能设为管理员'"
                  @click="toggleAdmin(row)"
                >
                  设为管理员
                </YzButton>
                <YzButton
                  v-else-if="row.role !== 'admin'"
                  variant="ghost"
                  :disabled="row.id === myId"
                  :title="row.id === myId ? '不能取消自己的管理员' : '取消管理员（他自己有别的管理员时才行）'"
                  @click="toggleAdmin(row)"
                >
                  取消管理员
                </YzButton>
                <YzButton variant="ghost" @click="openReset(row)">重置密码</YzButton>
                <YzButton
                  variant="ghost"
                  :class="row.active ? 'user-danger-action' : ''"
                  @click="toggleActive(row)"
                >
                  {{ row.active ? '停用' : '启用' }}
                </YzButton>
              </div>
            </template>
          </vxe-column>
        </vxe-table>
      </div>

      <UserCreateModal v-model:show="createOpen" @created="reload" />
      <UserEditModal v-model:show="editOpen" :user="editing" @saved="reload" />
      <UserPasswordModal v-model:show="resetOpen" :user="resetTarget" />
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ROLE_LABELS } from '../terms.js'
import api from '../api/index.js'
import { currentUser, resolveAuth } from '../auth.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import EmptyState from '../components/EmptyState.vue'
import FeishuMark from '../components/FeishuMark.vue'
import YzButton from '../components/ui/YzButton.vue'
import YzCheckbox from '../components/ui/YzCheckbox.vue'
import UserCreateModal from './admin/UserCreateModal.vue'
import UserEditModal from './admin/UserEditModal.vue'
import UserPasswordModal from './admin/UserPasswordModal.vue'

// 人员管理是全局台账，只有管理员能进。
// 后端对写操作本来就会拒（403），但菜单入口和页面本身也不该给非管理员看到 ——
// 给一个看得见点不动的页面，比直接报错更难懂。
// 管理员不再只看 role='admin'：任何角色成员都可以被设为管理员（users.is_admin）
const isAdmin = computed(
  () => Boolean(currentUser.value?.is_admin) || currentUser.value?.role === 'admin'
)
const myId = computed(() => currentUser.value?.user_id || currentUser.value?.id || '')

/** lead 恒为管理员（后端 is_admin 也是这么算的），所以别处不用再判 role */
function isAdminRow(row) {
  return Boolean(row.is_admin) || row.role === 'admin'
}
const meName = computed(() => currentUser.value?.name || '未知')

const rows = ref([])
// 表格高度：行少贴合内容，行多封顶 560 内滚
const tableHeight = computed(() => tableHeightFor(rows.value))
// 表格滚动位置：离开页面再回来时恢复到上次看的位置
const { tableRef: usersTable } = useTableScroll(rows, 'users')
const loading = ref(false)
const loadError = ref(null)
const showInactive = ref(false)

const createOpen = ref(false)
const editOpen = ref(false)
const resetOpen = ref(false)
const editing = ref(null)
const resetTarget = ref(null)

function roleLabel(role) {
  return ROLE_LABELS[role] || role || '—'
}

function userInitial(name) {
  return String(name || '').trim().charAt(0) || '·'
}

const emptyText = computed(() => {
  if (loading.value) return '加载中…'
  if (loadError.value) return '加载失败，请点上方「重试」'
  return '还没有成员。点「新建账号」添加第一个。'
})

async function reload() {
  // 非管理员不进这个页面，也不去拉人员列表 ——
  // 拉了也是白拉（写操作会被后端拒），只会让页面多一次无意义的请求。
  if (!isAdmin.value) return
  loading.value = true
  loadError.value = null
  try {
    rows.value = await api.adminUsers({ includeInactive: showInactive.value })
  } catch (e) {
    loadError.value = e
  } finally {
    loading.value = false
  }
}

function openEdit(row) {
  editing.value = row
  editOpen.value = true
}

function openReset(row) {
  resetTarget.value = row
  resetOpen.value = true
}

/** 设 / 取消管理员。任何角色成员都可以被设为管理员，他的 role 不变。 */
async function toggleAdmin(row) {
  const next = !isAdminRow(row)
  const ok = await confirm({
    title: next ? `把「${row.name}」设为管理员？` : `取消「${row.name}」的管理员？`,
    content: next
      ? '管理员能管人员和空间；他原来的角色不变，提交验收、判打回等流程里的活照旧。'
      : '取消后他就不能再管人员和空间了（角色不变）。',
    positiveText: next ? '设为管理员' : '取消管理员',
    type: next ? 'info' : 'warning',
  })
  if (!ok) return
  try {
    await api.setAdmin(row.id, next)
    notify.success(next ? `已把 ${row.name} 设为管理员` : `已取消 ${row.name} 的管理员`)
    await reload()
    // 改的是自己：重问一次 /api/auth/me，导航菜单跟着变（不然点了取消菜单还在）
    if (row.id === myId.value) await resolveAuth(true)
  } catch (e) {
    notify.error(e)
  }
}

async function toggleActive(row) {
  // nextState 是「点完之后的启用状态」，不是「要执行的动作」。
  // 这两个东西差一个取反，混用会把标题、文案和 API 调用同时搞反
  // （浏览器回归抓到的就是这个：给启用的人点「停用」，弹窗却说「启用」）。
  const nextState = !row.active
  const willDeactivate = !nextState
  const ok = await confirm({
    title: willDeactivate ? `停用「${row.name}」？` : `启用「${row.name}」？`,
    content: willDeactivate
      ? '停用后对方无法登录，已登录的会话也会立即失效。'
      : '启用后对方可以用原密码重新登录。',
    positiveText: willDeactivate ? '停用' : '启用',
    type: willDeactivate ? 'warning' : 'info',
  })
  if (!ok) return
  try {
    if (willDeactivate) await api.deactivateUser(row.id)
    else await api.activateUser(row.id)
    notify.success(willDeactivate ? '已停用' : '已启用')
    reload()
  } catch (e) {
    notify.error(e)
  }
}

onMounted(reload)

// 「显示已停用」切换后要重拉列表，否则勾了也没变化
watch(showInactive, () => reload())
</script>

<style scoped>
.users-perm-note {
  margin: 0.375rem 0 0;
}
.user-person {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}
.user-avatar {
  display: grid;
  place-items: center;
  flex: none;
  width: 1.5rem;
  height: 1.5rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-well);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-micro);
  font-weight: 600;
}
.user-cell-main {
  font-weight: 500;
  color: var(--yz-ink);
}
.yz-mono {
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
/* 状态：小圆点 + 文字（不靠颜色单独传意），启用绿点、停用灰点 */
.user-state {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
}
/* 飞书列头：品牌标识 + 文字，和其它列的文字头对齐 */
.user-feishu-head {
  display: inline-flex;
  align-items: center;
  gap: 0.3125rem;
}
.user-state--on .yz-dot {
  background: var(--yz-state-done);
}
.user-state--off {
  color: var(--yz-ink-ghost);
}
.user-state--off .yz-dot {
  background: var(--yz-state-idle);
}
/* 「停用」是破坏性动作，但整列都是 ghost 按钮 —— 用危险色文字标出来，不换成红底
   （一行四个红底按钮会让整列变成一片警报） */
.user-danger-action {
  color: var(--yz-danger);
}
.yz-note--inline {
  margin: 0;
}
</style>
