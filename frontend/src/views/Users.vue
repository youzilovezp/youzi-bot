<template>
  <div>
    <div v-if="!isAdmin" class="notice-banner" role="status">
      <span>只有管理员能管理人员。当前账号（{{ meName }}）没有这个权限。</span>
    </div>

    <template v-else>
    <header class="pm-page-head">
      <div class="pm-page-head-main">
        <h2 id="page-title">人员</h2>
        <p class="pm-page-sub">
          管理员可新建账号、调整角色、停用或启用账号、重置密码。
        </p>
        <!-- 权限类说明是「首次进入即知」的那一类：管理员进来也要知道自己管的是全局台账，
             不是某个项目的人。非管理员看的是上面那条横幅（更直接的「你没这个权限」）。 -->
        <p class="note users-perm-note">只有管理员能管这里；管理员的任何改动都会记进审计。</p>
      </div>
      <div class="pm-page-actions">
        <n-checkbox v-model:checked="showInactive" aria-label="显示已停用">显示已停用</n-checkbox>
        <n-button :loading="loading" @click="reload">刷新</n-button>
        <n-button type="primary" @click="openCreate">新建账号</n-button>
      </div>
    </header>

    <div v-if="loadError" class="error-banner" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <div class="table-panel">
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
          <span class="cell-person">
            <span class="cell-avatar" aria-hidden="true">{{ userInitial(row.name) }}</span>
            <span class="cell-main">{{ row.name }}</span>
          </span>
        </template>
      </vxe-column>
      <vxe-column field="username" title="账号" min-width="118">
        <template #default="{ row }">
          <span class="mono-code">{{ row.username }}</span>
        </template>
      </vxe-column>
      <vxe-column field="role" title="角色" width="92">
        <template #default="{ row }">
          <span class="role-badge">{{ roleLabel(row.role) }}</span>
        </template>
      </vxe-column>

      <!-- 管理员是独立标记：任何角色成员都可以被设为管理员（role 仍是他的流程角色） -->
      <vxe-column field="is_admin" title="管理员" width="88">
        <template #default="{ row }">
          <span v-if="isAdminRow(row)" class="user-state user-state--on">
            <i class="pm-dot" aria-hidden="true" />
            是
          </span>
          <span v-else class="note note--inline">—</span>
        </template>
      </vxe-column>
      <vxe-column field="team" title="团队" width="104">
        <template #default="{ row }">
          <span v-if="row.team">{{ row.team }}</span>
          <span v-else class="note note--inline">—</span>
        </template>
      </vxe-column>
      <vxe-column field="feishu_open_id" title="飞书" width="104">
        <template #default="{ row }">
          <span
            v-if="row.feishu_open_id"
            class="user-state user-state--on"
            :title="`已绑定 ${row.feishu_open_id}`"
          >
            <i class="pm-dot" aria-hidden="true" />
            已绑定
          </span>
          <span
            v-else
            class="user-state user-state--off"
            title="没绑飞书账号，只能用账号密码登录"
          >
            <i class="pm-dot" aria-hidden="true" />
            未绑定
          </span>
        </template>
      </vxe-column>
      <vxe-column field="active" title="状态" width="86">
        <template #default="{ row }">
          <span class="user-state" :class="row.active ? 'user-state--on' : 'user-state--off'">
            <i class="pm-dot" aria-hidden="true" />
            {{ row.active ? '启用' : '停用' }}
          </span>
        </template>
      </vxe-column>
      <vxe-column title="操作" width="326">
        <template #default="{ row }">
          <div class="action-cell">
            <n-button size="small" quaternary @click="openEdit(row)">改信息</n-button>
            <n-button
              v-if="!isAdminRow(row)"
              size="small"
              quaternary
              :disabled="!row.active"
              :title="row.active ? '设为管理员：能管人员和空间' : '停用的账号不能设为管理员'"
              @click="toggleAdmin(row)"
            >
              设为管理员
            </n-button>
            <n-button
              v-else-if="row.role !== 'admin'"
              size="small"
              quaternary
              :disabled="row.id === myId"
              :title="row.id === myId ? '不能取消自己的管理员' : '取消管理员（他自己有别的管理员时才行）'"
              @click="toggleAdmin(row)"
            >
              取消管理员
            </n-button>
            <n-button size="small" quaternary @click="openReset(row)">重置密码</n-button>
            <n-button
              size="small"
              quaternary
              :type="row.active ? 'error' : 'default'"
              @click="toggleActive(row)"
            >
              {{ row.active ? '停用' : '启用' }}
            </n-button>
          </div>
        </template>
      </vxe-column>
    </vxe-table>
    </div>

    <!-- 建号 -->
    <n-modal
      :show="createOpen"
      :mask-closable="false"
      preset="card"
      :bordered="false"
      title="新建账号"
      class="pm-modal"
      :style="{ width: 'min(520px, 92vw)' }"
      @update:show="(v) => (createOpen = v)"
    >
        <p class="note">
          新建后把账号和初始密码发给本人。
        </p>
        <div class="field-row">
          <label class="field-label field-label--required" for="new-name">姓名</label>
          <n-input
            :input-props="{ id: 'new-name', 'aria-required': 'true' }"
            v-model:value="form.name"
            placeholder="如：李四"
          />
        </div>
        <div class="field-row">
          <label class="field-label field-label--required" for="new-username">登录账号</label>
          <n-input
            :input-props="{ id: 'new-username', 'aria-required': 'true' }"
            v-model:value="form.username"
            placeholder="用英文字母，如 lisi"
          />
          <p class="field-hint">登录名需唯一</p>
        </div>
        <div class="field-row">
          <label class="field-label field-label--required" for="new-password">初始密码</label>
          <n-input
            type="password"
            show-password-on="click"
            :input-props="{ id: 'new-password', 'aria-required': 'true' }"
            v-model:value="form.password"
            placeholder="至少 6 位"
          />
          <p class="field-hint">建议本人登录后修改</p>
        </div>
        <div class="field-row">
          <span class="field-label field-label--required">角色</span>
          <n-select
            v-model:value="form.role"
            :options="roleOptions"
            aria-label="新建角色"
          />
          <p class="field-hint">角色决定权限范围</p>
        </div>
        <div class="field-grid">
          <div>
            <label class="field-label field-label--optional" for="new-team">团队</label>
            <n-input :input-props="{ id: 'new-team' }" v-model:value="form.team" placeholder="如：后端组" />
          </div>
          <div>
            <label class="field-label field-label--optional" for="new-feishu">飞书账号</label>
            <n-input
              :input-props="{ id: 'new-feishu' }"
              v-model:value="form.feishu_open_id"
              placeholder="如 ou_xxx"
            />
          </div>
        </div>
        <p class="field-hint">绑定飞书账号后可用飞书登录；留空则仅用账号密码登录</p>
        <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>
      <template #footer>
        <div class="field-actions">
          <n-button :disabled="submitting" @click="createOpen = false">取消</n-button>
          <n-button type="primary" :loading="submitting" :disabled="submitting" @click="submitCreate">
            开好账号
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 改信息 -->
    <n-modal
      :show="editOpen"
      :mask-closable="false"
      preset="card"
      :bordered="false"
      title="改成员信息"
      class="pm-modal"
      :style="{ width: 'min(520px, 92vw)' }"
      @update:show="(v) => (editOpen = v)"
    >
        <div class="field-row">
          <label class="field-label field-label--required" for="edit-name">姓名</label>
          <n-input
            :input-props="{ id: 'edit-name', 'aria-required': 'true' }"
            v-model:value="editForm.name"
            placeholder="如：李四"
          />
        </div>
        <div class="field-row">
          <span class="field-label field-label--required">角色</span>
          <n-select
            v-model:value="editForm.role"
            :options="roleOptions"
            aria-label="修改角色"
          />
          <p class="field-hint">改角色等于改权限，只有管理员该动</p>
        </div>
        <div class="field-grid">
          <div>
            <label class="field-label field-label--optional" for="edit-team">团队</label>
            <n-input :input-props="{ id: 'edit-team' }" v-model:value="editForm.team" placeholder="如：后端组" />
          </div>
          <div>
            <label class="field-label field-label--optional" for="edit-feishu">飞书账号</label>
            <n-input
              :input-props="{ id: 'edit-feishu' }"
              v-model:value="editForm.feishu_open_id"
              placeholder="如 ou_xxx"
            />
          </div>
        </div>
        <p class="field-hint">清空飞书账号＝不绑定，那他就只能用账号密码登录</p>
        <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>
      <template #footer>
        <div class="field-actions">
          <n-button :disabled="submitting" @click="editOpen = false">取消</n-button>
          <n-button type="primary" :loading="submitting" :disabled="submitting" @click="submitEdit">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 重置密码 -->
    <n-modal
      :show="resetOpen"
      :mask-closable="false"
      preset="card"
      :bordered="false"
      title="重置密码"
      class="pm-modal"
      :style="{ width: 'min(440px, 92vw)' }"
      @update:show="(v) => (resetOpen = v)"
    >
        <p class="note">
          重置后对方的登录会话会立即失效，需要用新密码重新登录。
        </p>
        <div class="field-row">
          <label class="field-label field-label--required" for="reset-password">新密码</label>
          <n-input
            type="password"
            show-password-on="click"
            :input-props="{ id: 'reset-password', 'aria-required': 'true' }"
            v-model:value="resetPassword"
            placeholder="至少 6 位"
          />
          <p class="field-hint">把新密码告诉本人</p>
        </div>
        <div v-if="formError" class="field-error" role="alert">{{ formError }}</div>
      <template #footer>
        <div class="field-actions">
          <n-button :disabled="submitting" @click="resetOpen = false">取消</n-button>
          <n-button type="primary" :loading="submitting" :disabled="submitting" @click="submitReset">
            重置密码
          </n-button>
        </div>
      </template>
    </n-modal>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ROLE_LABELS } from '../terms.js'
import api from '../api/index.js'
import { currentUser, resolveAuth } from '../auth.js'
import { useTableScroll } from '../composables/useTableScroll.js'
import { confirm, errorText, notify } from '../feedback.js'
import { tableHeightFor } from '../utils/tableHeight.js'
import EmptyState from '../components/EmptyState.vue'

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
const formError = ref('')
const submitting = ref(false)

const createOpen = ref(false)
const editOpen = ref(false)
const resetOpen = ref(false)
const editingId = ref('')
const resetTarget = ref(null)
const resetPassword = ref('')

const form = reactive({ name: '', username: '', password: '', role: 'dev', team: '', feishu_open_id: '' })
const editForm = reactive({ name: '', role: 'dev', team: '', feishu_open_id: '' })

// 角色选项：label 走 terms.js 的 ROLE_LABELS，保证全站一个说法
// （之前这里写的是「Lead」，通知页写的是「Lead」，侧栏写的是「管理员」，
// 同一个角色三个叫法）。
const roleOptions = [
  { label: ROLE_LABELS.dev, value: 'dev' },
  { label: ROLE_LABELS.product, value: 'product' },
  { label: ROLE_LABELS.qa, value: 'qa' },
  { label: ROLE_LABELS.admin, value: 'admin' },
]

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

function openCreate() {
  form.name = ''
  form.username = ''
  form.password = ''
  form.role = 'dev'
  form.team = ''
  form.feishu_open_id = ''
  formError.value = ''
  createOpen.value = true
}

async function submitCreate() {
  if (submitting.value) return
  formError.value = ''
  if (!form.name.trim()) {
    formError.value = '姓名不能为空'
    return
  }
  if (!form.username.trim()) {
    formError.value = '账号不能为空'
    return
  }
  if (!form.password) {
    formError.value = '密码不能为空'
    return
  }
  submitting.value = true
  try {
    await api.createUser({
      name: form.name.trim(),
      username: form.username.trim(),
      password: form.password,
      role: form.role,
      team: form.team.trim() || null,
      feishu_open_id: form.feishu_open_id.trim() || null,
    })
    createOpen.value = false
    notify.success(`已建好账号：${form.name.trim()}`)
    reload()
  } catch (e) {
    formError.value = errorText(e)
  } finally {
    submitting.value = false
  }
}

function openEdit(row) {
  editingId.value = row.id
  editForm.name = row.name
  editForm.role = row.role
  editForm.team = row.team || ''
  editForm.feishu_open_id = row.feishu_open_id || ''
  formError.value = ''
  editOpen.value = true
}

async function submitEdit() {
  if (submitting.value) return
  formError.value = ''
  submitting.value = true
  try {
    await api.updateUser(editingId.value, {
      name: editForm.name.trim(),
      role: editForm.role,
      team: editForm.team.trim(),
      // 总是传字符串："" = 解绑；不改时传原值，后端对比后 no-op
      feishu_open_id: editForm.feishu_open_id.trim(),
    })
    editOpen.value = false
    notify.success('已保存')
    reload()
  } catch (e) {
    formError.value = errorText(e)
  } finally {
    submitting.value = false
  }
}

function openReset(row) {
  resetTarget.value = row
  resetPassword.value = ''
  formError.value = ''
  resetOpen.value = true
}

async function submitReset() {
  if (submitting.value) return
  formError.value = ''
  if (!resetPassword.value) {
    formError.value = '新密码不能为空'
    return
  }
  submitting.value = true
  try {
    await api.resetPassword(resetTarget.value.id, { new_password: resetPassword.value })
    resetOpen.value = false
    notify.success(`已重置「${resetTarget.value.name}」的密码`)
  } catch (e) {
    formError.value = errorText(e)
  } finally {
    submitting.value = false
  }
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
.role-badge {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border: 1px solid var(--pm-line);
  border-radius: 999px;
  background: var(--pm-surface);
  font-size: var(--pm-text-caption);
  font-weight: 500;
  line-height: 1;
  color: var(--pm-ink-soft);
  white-space: nowrap;
}
/* 状态：小圆点 + 文字（不靠颜色单独传意），启用绿点、停用灰点 */
.user-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.user-state--on .pm-dot {
  background: var(--pm-state-done);
}
.user-state--off {
  color: var(--pm-ink-ghost);
}
.user-state--off .pm-dot {
  background: var(--pm-state-idle);
}
.note--inline {
  margin: 0;
}
</style>
