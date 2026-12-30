<script setup>
/**
 * 一张空间卡：改名 / 成员 / 空间里的项目。
 *
 * 为什么拆出来：空间页原来把「建空间 + 每张卡的改名、成员、项目、挪归属」
 * 全塞在一个 586 行的文件里，卡与卡之间的状态（改名中、报错）互相看不见也
 * 不好查。这里只管**一张卡长什么样、点了之后要发什么事件**，
 * 在途锁（acting / actingKey）与真正的接口调用留在页面里 ——
 * 锁必须是整页一份，否则连点两张卡的按钮会重复提交。
 *
 * class 名沿用 bl-space 系列：回归脚本按 `section.bl-space` 定位空间卡。
 */
import { computed } from 'vue'
import { LucideX } from '@lucide/vue'
import { roleName as roleLabel } from '../../terms.js'
import YzButton from '../../components/ui/YzButton.vue'
import YzInput from '../../components/ui/YzInput.vue'
import YzSelect from '../../components/ui/YzSelect.vue'

const props = defineProps({
  space: { type: Object, required: true },
  isAdmin: { type: Boolean, default: false },
  /** 全部成员（只用来填「加成员」下拉） */
  users: { type: Array, default: () => [] },
  /** 全部项目（只用来填「挪进来」下拉） */
  projects: { type: Array, default: () => [] },
  /** 整页在途锁：操作期间所有按钮禁用，防连点重复提交 */
  acting: { type: Boolean, default: false },
  actingKey: { type: String, default: '' },
  /** 正在改名的空间 id（null = 没有卡在改名） */
  renamingId: { type: [String, Number], default: null },
  renameText: { type: String, default: '' },
  renameError: { type: String, default: '' },
})

const emit = defineEmits([
  'update:renameText',
  'start-rename',
  'cancel-rename',
  'submit-rename',
  'remove-space',
  'add-member',
  'remove-member',
  'move-out',
  'move-in',
  'change-owner',
])

const isRenaming = computed(() => props.renamingId === props.space.id)

/** 候选人 = 启用的人里不在这个空间的 */
const memberOptions = computed(() => {
  const inSpace = new Set(props.space.members.map((m) => m.id))
  return props.users
    .filter((u) => u.active !== false && !inSpace.has(u.id))
    .map((u) => ({ label: `${u.name}（${roleLabel(u.role)}）`, value: u.id }))
})

/** 可挪进这个空间的项目 = 当前不在这个空间里的那些 */
const projectOptions = computed(() =>
  props.projects
    .filter((p) => p.space_id !== props.space.id)
    .map((p) => ({
      label: p.space_name ? `${p.name}（现在在「${p.space_name}」）` : p.name,
      value: p.id,
    }))
)

/** 负责人候选：启用的人；当前负责人不在候选里（比如已停用）时补上，否则下拉显示空白 */
function ownerSelectOptions(p) {
  const opts = props.users
    .filter((u) => u.active !== false)
    .map((u) => ({ label: u.name, value: u.id }))
  if (p.pm_id && !opts.some((o) => o.value === p.pm_id)) {
    opts.unshift({ label: p.pm_name || p.pm_id, value: p.pm_id })
  }
  return opts
}

const renameDisabled = computed(
  () =>
    !props.renameText.trim() ||
    props.renameText.trim() === props.space.name ||
    props.acting
)
</script>

<template>
  <!-- 带上 bl-card：暗色回归按 `.bl-card` 找「卡片」；这里的空间卡是同类表面，
       但样式只写在 .bl-space 上（看板卡片的 .bl-card 由 BoardSlice 负责）。 -->
  <section class="bl-card bl-space" :aria-label="`空间：${space.name}`">
    <div class="bl-space-head">
      <template v-if="isRenaming">
        <label class="sr-only" :for="`rename-${space.id}`">空间新名称</label>
        <div class="bl-space-rename">
          <YzInput
            :id="`rename-${space.id}`"
            :model-value="renameText"
            aria-required="true"
            placeholder="空间名称"
            @update:model-value="emit('update:renameText', $event)"
            @keyup.enter="emit('submit-rename', space)"
            @keydown.esc="emit('cancel-rename')"
          />
        </div>
        <YzButton
          variant="ghost"
          :disabled="renameDisabled"
          :loading="acting && actingKey === `rename:${space.id}`"
          @click="emit('submit-rename', space)"
        >
          保存
        </YzButton>
        <YzButton variant="ghost" :disabled="acting" @click="emit('cancel-rename')">取消</YzButton>
        <p v-if="renameError" class="spaces-error spaces-error-line" role="alert">
          {{ renameError }}
        </p>
      </template>
      <template v-else>
        <h3 class="bl-ov-name">{{ space.name }}</h3>
        <span class="bl-hint">
          创建者 {{ space.creator_name || '—' }} · {{ space.members.length }} 人 ·
          {{ space.projects.length }} 个项目
        </span>
        <span class="bl-head-spacer"></span>
        <YzButton v-if="isAdmin" variant="ghost" :disabled="acting" @click="emit('start-rename', space)">改名</YzButton>
        <YzButton
          v-if="isAdmin"
          variant="ghost"
          class="space-danger-action"
          :disabled="space.projects.length > 0 || acting"
          :title="space.projects.length ? '先把空间里的项目挪走再删' : '删掉这个空空间'"
          @click="emit('remove-space', space)"
        >
          删除空间
        </YzButton>
      </template>
    </div>

    <!-- 成员：创建者移不出去（负责人由创建者关联） -->
    <div class="bl-field">
      <span class="bl-label">成员</span>
      <div class="bl-member-row">
        <span v-for="m in space.members" :key="m.id" class="bl-member-chip">
          <span class="bl-owner-face bl-owner-face--sm" aria-hidden="true">
            {{ m.name.slice(0, 1) }}
          </span>
          <span class="bl-chip-text">{{ m.name }}</span>
          <span class="bl-chip-role">
            {{ roleLabel(m.role) }}{{ m.is_admin ? ' · 管理员' : '' }}{{ m.is_creator ? ' · 创建者' : '' }}
          </span>
          <button
            v-if="isAdmin && !m.is_creator"
            type="button"
            class="bl-chip-x"
            :disabled="acting"
            :aria-label="`把 ${m.name} 移出空间`"
            :title="`把 ${m.name} 移出空间`"
            @click="emit('remove-member', space, m)"
          >
            <LucideX :size="11" aria-hidden="true" />
          </button>
        </span>
        <!-- 选完立刻回到未选态（model-value 恒为 null），所以同一张卡可以连着加好几个人 -->
        <div v-if="isAdmin" class="bl-add-select">
          <YzSelect
            :model-value="null"
            placeholder="添加成员"
            aria-label="添加成员"
            :disabled="acting"
            :options="memberOptions"
            @update:model-value="(uid) => emit('add-member', space, uid)"
          />
        </div>
      </div>
    </div>

    <!-- 空间里的项目：可以挪走；也可以把别处的项目挪进来 -->
    <div class="bl-field">
      <span class="bl-label">空间里的项目</span>
      <p v-if="!space.projects.length" class="bl-hint">这个空间还没有项目。</p>
      <ul v-else class="bl-space-boards">
        <li v-for="p in space.projects" :key="p.id" class="bl-space-board-row">
          <router-link class="bl-task-title bl-space-board-title" :to="`/projects/${p.id}`">
            {{ p.name }}
          </router-link>
          <div class="bl-space-board-meta">
            <span class="bl-hint">负责人</span>
            <div v-if="isAdmin && p.can_set_owner" class="bl-space-owner-select">
              <YzSelect
                :model-value="p.pm_id"
                :options="ownerSelectOptions(p)"
                aria-label="项目负责人"
                placeholder="默认是你自己"
                :disabled="acting"
                @update:model-value="(uid) => emit('change-owner', p, uid)"
              />
            </div>
            <span v-else class="bl-hint">{{ p.pm_name || '未指定' }}</span>
          </div>
          <span class="bl-head-spacer"></span>
          <YzButton
            v-if="isAdmin"
            variant="ghost"
            :disabled="acting"
            @click="emit('move-out', space, p)"
          >
            移出空间
          </YzButton>
        </li>
      </ul>
      <div v-if="isAdmin" class="bl-add-select bl-add-select--wide">
        <YzSelect
          :model-value="null"
          placeholder="把项目挪进这个空间"
          aria-label="把项目挪进这个空间"
          :disabled="acting"
          :options="projectOptions"
          @update:model-value="(pid) => emit('move-in', { id: pid }, space.id)"
        />
      </div>
    </div>
  </section>
</template>

<style scoped>
/* class 名沿用 bl-space 系列（回归按 section.bl-space 定位），外观按新 token 重做 */
.bl-space {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 1rem;
  background: var(--yz-card);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
  box-shadow: var(--yz-shadow-card);
}
.bl-space-head {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.bl-ov-name {
  margin: 0;
  font-size: var(--yz-text-card-title);
  font-weight: 600;
  color: var(--yz-ink);
}
.bl-hint {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.bl-head-spacer {
  flex: 1;
  min-width: 0;
}
/* 宽度挂在包裹层：YzSelect / YzInput 的根不渲染 DOM，class 落不到可见控件上 */
.bl-space-rename {
  width: 16rem;
  max-width: 100%;
}
.bl-field {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}
.bl-label {
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-caption);
  font-weight: 500;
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
  min-height: 1.75rem;
  padding: 0 0.375rem 0 0.5rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-well);
  font-size: var(--yz-text-sm);
  color: var(--yz-ink);
}
.bl-owner-face--sm {
  display: grid;
  place-items: center;
  flex: none;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: var(--yz-radius-pill);
  background: var(--yz-card);
  color: var(--yz-ink-soft);
  font-size: var(--yz-text-micro);
  font-weight: 600;
}
.bl-chip-role {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.bl-chip-text {
  color: var(--yz-ink);
  font-weight: 500;
}
/* 24×24：WCAG 2.5.8 的下限；命中区靠 chip 自己的行高兜住 */
.bl-chip-x {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  margin: 0 -2px;
  border: 0;
  border-radius: var(--yz-radius-pill);
  background: transparent;
  color: var(--yz-ink-ghost);
  cursor: pointer;
  transition: background-color var(--yz-dur) var(--yz-ease), color var(--yz-dur) var(--yz-ease);
}
.bl-chip-x:hover:not(:disabled) {
  background: var(--yz-danger-tint);
  color: var(--yz-danger);
}
.bl-chip-x:focus-visible {
  outline: 2px solid var(--yz-accent);
  outline-offset: 1px;
  color: var(--yz-danger);
}
.bl-chip-x:disabled {
  opacity: 0.5;
  cursor: default;
}
.bl-add-select {
  width: 14rem;
  max-width: 100%;
}
.bl-add-select--wide {
  width: 18rem;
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
  padding: 0.25rem 0.625rem;
  border-radius: var(--yz-radius-control);
  background: var(--yz-well);
  font-size: var(--yz-text-sm);
}
.bl-space-board-title {
  min-width: 8rem;
  color: var(--yz-ink);
  font-weight: 500;
  text-decoration: none;
}
.bl-space-board-title:hover {
  color: var(--yz-accent);
  text-decoration: underline;
}
.bl-space-board-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.375rem;
  min-width: 0;
}
.bl-space-owner-select {
  width: 8.5rem;
  max-width: 100%;
}
/* 「删除空间」是破坏性动作，但整行都是 ghost 按钮 —— 用危险色文字标出来，
   不换成红底（一行两个红底会让整行变成警报） */
.space-danger-action {
  color: var(--yz-danger);
}
.spaces-error {
  margin: 0;
  flex-basis: 100%;
  color: var(--yz-danger-strong);
  font-size: var(--yz-text-caption);
}
.spaces-error-line {
  margin-top: 0.25rem;
}
</style>
