<script setup>
/**
 * 验收页的「待复验工单」区块。
 *
 * 为什么要这块（2026-12-24 角色改造的 A2 决策）：测试与产品两个角色都没有「看板」菜单，
 * 而工单复验（待确认 → 已关闭）的按钮原来只在看板卡片上 ——
 * 没有看板就没人能复验，工单永远卡在「待确认」。
 * 所以把复验入口放到验收页：这里本来就是验收人的工作台。
 *
 * 与「验收轮次」是两件事：轮次 = 提交验收后等人判结论；工单 = 研发修完等人复验。
 * 数据、加载、报错都收在这里 —— 页面只需要知道「有没有复验完」（done 事件）。
 *
 * class 名沿用 pm-verify-*：回归按 .pm-verify-section / .pm-verify-item 定位。
 */
import { onMounted, ref } from 'vue'
import api from '../../api/index.js'
import { errorText } from '../../feedback.js'
import { formatDateTime } from '../../utils/format.js'
import { SPIN_DELAY_MS } from '../../utils/spin.js'
import EmptyState from '../../components/EmptyState.vue'
import YzButton from '../../components/ui/YzButton.vue'
import YzSpinner from '../../components/ui/YzSpinner.vue'

defineProps({
  /** 整页在途锁：判通过进行中时，复验按钮也一起禁用（防两头同时提交） */
  busyId: { type: [String, Number], default: null },
})

const emit = defineEmits(['verify'])

const pendingRows = ref([])
const pendingLoading = ref(false)
const pendingError = ref(null)

async function loadPending() {
  pendingLoading.value = true
  pendingError.value = null
  try {
    const rows = await api.followUps({ status: '待确认' })
    pendingRows.value = rows || []
  } catch (e) {
    pendingError.value = e
    pendingRows.value = []
  } finally {
    pendingLoading.value = false
  }
}

function openVerify(row, passed) {
  emit('verify', row, passed)
}

/** 复验弹窗关掉后页面会调它：刷新自己的列表 */
defineExpose({ reload: loadPending })

onMounted(loadPending)
</script>

<template>
  <section class="pm-verify-section" aria-labelledby="verify-section-title">
    <header class="pm-verify-head">
      <div>
        <h3 id="verify-section-title" class="pm-verify-title">待复验工单</h3>
        <p class="yz-page-head__sub">研发说改好了，等你确认能不能关掉。</p>
      </div>
      <YzButton :loading="pendingLoading" @click="loadPending">刷新</YzButton>
    </header>

    <div v-if="pendingError" class="yz-banner yz-banner--error" role="alert">
      <span>加载失败：{{ errorText(pendingError) }}</span>
      <YzButton size="sm" @click="loadPending">重试</YzButton>
    </div>

    <YzSpinner :show="pendingLoading" :delay="SPIN_DELAY_MS">
      <div v-if="!pendingLoading && !pendingError && !pendingRows.length" class="pm-verify-empty">
        <EmptyState
          title="没有待复验的工单"
          description="研发提交复验后，工单会出现在这里等你确认。"
        />
      </div>
      <div v-else class="pm-verify-list">
        <article
          v-for="row in pendingRows"
          :key="row.id"
          class="pm-verify-item"
        >
          <div class="pm-verify-item-main">
            <span class="yz-mono">{{ row.code || '—' }}</span>
            <span class="pm-verify-item-title">{{ row.title }}</span>
            <span v-if="row.project_name" class="pm-verify-project">{{ row.project_name }}</span>
          </div>
          <div class="pm-verify-item-meta">
            <span v-if="row.assignee_name">负责人 {{ row.assignee_name }}</span>
            <span v-if="row.resolved_at">修好于 {{ formatDateTime(row.resolved_at) }}</span>
          </div>
          <div class="pm-verify-item-actions">
            <YzButton size="sm" @click="openVerify(row, false)">不通过</YzButton>
            <YzButton
              variant="primary"
              :disabled="busyId === row.id"
              @click="openVerify(row, true)"
            >
              通过
            </YzButton>
          </div>
        </article>
      </div>
    </YzSpinner>
  </section>
</template>

<style scoped>
.yz-mono {
  font-family: var(--yz-font-mono);
  font-size: var(--yz-text-caption);
  color: var(--yz-ink-soft);
}

.pm-verify-section {
  margin-top: 1.5rem;
  padding-top: 1rem;
  border-top: 1px solid var(--yz-line);
}
.pm-verify-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}
.pm-verify-title {
  margin: 0 0 0.25rem;
  font-size: var(--yz-text-card-title);
  font-weight: 600;
  color: var(--yz-ink);
}
.pm-verify-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.pm-verify-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  padding: 0.625rem 0.75rem;
  background: var(--yz-card);
  border: 1px solid var(--yz-line);
  border-radius: var(--yz-radius-card);
}
.pm-verify-item-main {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
  flex-wrap: wrap;
  min-width: 0;
}
.pm-verify-item-title {
  font-weight: 600;
  color: var(--yz-ink);
}
.pm-verify-project {
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.pm-verify-item-meta {
  display: flex;
  gap: 0.75rem;
  flex-wrap: wrap;
  color: var(--yz-ink-ghost);
  font-size: var(--yz-text-caption);
}
.pm-verify-item-actions {
  display: flex;
  gap: 0.5rem;
  flex-shrink: 0;
}
.pm-verify-empty {
  padding: 1rem 0;
}
</style>
