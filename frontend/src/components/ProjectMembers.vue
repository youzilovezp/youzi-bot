<template>
  <!-- 项目级成员：谁在这个项目里、是什么身份。
       这是「权限随项目走」的落地界面 —— 管理员在这里把某人的**项目内**身份
       改成研发 / 测试 / 产品 / 管理员，他在**这个项目**里的权限就跟着变
       （比如全局是研发、这个项目里是测试，那他能在这个项目里判结论）。

       为什么不用全局角色管这事：全局角色是「你是谁」，一个人同时参与多个项目时，
       每个项目里他是什么身份可能不同。改全局角色会把所有项目一起改了。

       谁能改：管理员（后端也这么判，前端只是不给不该有的按钮）。
       谁能看：项目成员与管理员 —— 成员有权知道自己在项目里的身份。 -->
  <section class="pm-members" :aria-label="`项目成员：${projectName || '当前项目'}`">
    <div class="pm-members-head">
      <div>
        <span class="yz-field-label">项目成员</span>
        <p class="pm-members-note">
          这里记的是<strong>在这个项目里</strong>的身份。改动只影响这个项目，不影响他在别的项目里的权限。
        </p>
      </div>
      <span class="pm-members-count tabular-nums">{{ members.length }} 人</span>
    </div>

    <p v-if="loading" class="pm-members-hint" role="status">正在加载项目成员…</p>
    <div v-else-if="error" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(error) }}</span>
      <YzButton size="sm" @click="reload">重试</YzButton>
    </div>

    <template v-else>
      <ul v-if="members.length" class="pm-members-list">
        <li v-for="m in members" :key="m.user_id" class="pm-member-row">
          <span class="pm-member-face" aria-hidden="true">
            {{ (m.name || '?').slice(0, 1) }}
          </span>
          <span class="pm-member-name">{{ m.name }}</span>
          <span class="pm-member-global">全局：{{ roleLabel(m.global_role) }}</span>

          <template v-if="canManage">
            <div class="pm-member-role">
              <YzSelect
                :model-value="m.role"
                :options="roleOptions"
                :aria-label="`${m.name} 在这个项目里的角色`"
                :disabled="busy === `role:${m.user_id}`"
                @update:model-value="(r) => changeRole(m, r)"
              />
            </div>
            <YzButton
              variant="ghost"
              class="yz-btn--danger-text"
              :disabled="busy === `rm:${m.user_id}`"
              :aria-label="`把 ${m.name} 移出项目`"
              :title="`把 ${m.name} 移出项目`"
              @click="removeMember(m)"
            >
              移出
            </YzButton>
          </template>
          <span v-else class="pm-member-role-text">项目内：{{ roleLabel(m.role) }}</span>
        </li>
      </ul>
      <p v-else class="pm-members-hint">这个项目还没有成员记录。</p>

      <!-- 加人：只有管理员看得见 -->
      <div v-if="canManage" class="pm-members-add">
        <div class="pm-member-add-select">
          <YzSelect
            :model-value="null"
            placeholder="把人加进项目"
            aria-label="把人加进项目"
            :options="candidateOptions"
            :disabled="busy === 'add' || !candidateOptions.length"
            @update:model-value="(uid) => addMember(uid)"
          />
        </div>
      </div>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import api from '../api/index.js'
import { currentUser } from '../auth.js'
import { confirm, errorText, notify } from '../feedback.js'
import { roleName as roleLabel } from '../terms.js'
import YzButton from './ui/YzButton.vue'
import YzSelect from './ui/YzSelect.vue'

const props = defineProps({
  projectId: { type: String, required: true },
  projectName: { type: String, default: '' },
})

const members = ref([])
const loading = ref(false)
const error = ref(null)
const busy = ref('')
const candidates = ref([])

/** 改项目成员只有管理员（后端也这么判）。 */
const canManage = computed(() => {
  const u = currentUser.value
  return Boolean(u?.is_admin) || u?.role === 'admin'
})

const roleOptions = [
  { label: '研发', value: 'dev' },
  { label: '测试', value: 'qa' },
  { label: '产品', value: 'product' },
  { label: '管理员', value: 'admin' },
]

/** 候选人 = 启用的人里不在这个项目里的。 */
const candidateOptions = computed(() => {
  const inProject = new Set(members.value.map((m) => m.user_id))
  return (candidates.value || [])
    .filter((u) => u.active !== false && !inProject.has(u.id))
    .map((u) => ({ label: `${u.name}（${roleLabel(u.role)}）`, value: u.id }))
})

async function load() {
  loading.value = true
  error.value = null
  try {
    members.value = await api.projectMembers(props.projectId)
    // 候选人需要全部启用用户：只有管理员要加人，才去拉这个列表。
    if (canManage.value && !candidates.value.length) {
      try {
        candidates.value = await api.adminUsers()
      } catch (e) {
        // 拉不到候选人只影响「加人」，不影响成员列表本身。
        candidates.value = []
      }
    }
  } catch (e) {
    error.value = e
  } finally {
    loading.value = false
  }
}

function reload() {
  return load()
}

onMounted(load)
watch(() => props.projectId, load)

async function changeRole(m, role) {
  if (!role || role === m.role) return
  busy.value = `role:${m.user_id}`
  try {
    await api.setProjectMemberRole(props.projectId, m.user_id, role)
    notify.success(`「${m.name}」在本项目里的身份已改为${roleLabel(role)}`)
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    busy.value = ''
  }
}

async function addMember(userId) {
  if (!userId) return
  busy.value = 'add'
  try {
    const u = (candidates.value || []).find((x) => x.id === userId)
    await api.addProjectMember(props.projectId, {
      user_id: userId,
      role: u?.role,
    })
    notify.success(`「${u?.name || '成员'}」已加入项目`)
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    busy.value = ''
  }
}

async function removeMember(m) {
  const ok = await confirm({
    title: `把「${m.name}」移出项目？`,
    content: '他在这个项目里的权限会随之收回。工单与历史记录都不会被删。',
    positiveText: '移出项目',
    type: 'warning',
  })
  if (!ok) return
  busy.value = `rm:${m.user_id}`
  try {
    await api.removeProjectMember(props.projectId, m.user_id)
    notify.success(`「${m.name}」已移出项目`)
    await load()
  } catch (e) {
    notify.error(e)
  } finally {
    busy.value = ''
  }
}

defineExpose({ reload })
</script>

<style scoped>
.pm-members {
  margin-top: 1rem;
  padding: 0.75rem 1rem;
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-control);
  background: var(--yz-panel);
}
.pm-members-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.5rem;
}
.pm-members-note {
  margin: 0.25rem 0 0;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.pm-members-count {
  flex: none;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}
.pm-members-hint {
  margin: 0;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-ghost);
}
.pm-members-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.pm-member-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.375rem 0;
  border-top: 1px solid var(--yz-line-subtle);
}
.pm-member-face {
  display: grid;
  place-items: center;
  flex: none;
  width: 1.5rem;
  height: 1.5rem;
  border: 1px solid var(--yz-line);
  border-radius: 50%;
  background: var(--yz-well);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-micro);
  font-weight: 600;
}
.pm-member-name {
  font-weight: 600;
  color: var(--yz-ink);
}
.pm-member-global {
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.pm-member-role {
  width: 6.75rem;
  margin-left: auto;
}
.pm-member-role-text {
  margin-left: auto;
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}
.pm-members-add {
  padding-top: 0.5rem;
  border-top: 1px solid var(--yz-line-subtle);
}
.pm-member-add-select {
  width: 13.75rem;
  max-width: 100%;
}
/* 行内的移出是破坏性操作：只换文字色，不铺红底 */
.yz-btn--danger-text {
  color: var(--yz-danger);
}
.yz-btn--danger-text:hover:not(:disabled) {
  background: var(--yz-danger-tint);
  color: var(--yz-danger-strong);
}
</style>
