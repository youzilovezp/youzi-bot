<template>
  <div>
    <h2>度量</h2>
    <div class="note">
      团队层出比率，个人层只出事实清单（不出比率、不排名）。
      口径版本 <b>{{ meta.caliber_version || '—' }}</b>，
      计算时间 <span class="tabular-nums">{{ formatDateTime(meta.computed_at) }}</span>。
    </div>

    <n-space style="margin-bottom: 12px">
      <n-button :type="tab === 'team' ? 'primary' : 'default'" @click="setTab('team')">
        团队层
      </n-button>
      <n-button :type="tab === 'personal' ? 'primary' : 'default'" @click="setTab('personal')">
        个人层
      </n-button>
      <n-button :loading="loading" @click="reload">刷新</n-button>
    </n-space>

    <div v-if="loadError" class="retry-bar" role="alert">
      <span>加载失败：{{ errorText(loadError) }}</span>
      <n-button size="small" @click="reload">重试</n-button>
    </div>

    <!-- 团队层：三个指标 -->
    <div v-if="tab === 'team'">
      <n-space style="margin-bottom: 12px">
        <n-card title="接手数" style="width: 230px">
          <div class="big stat-value">{{ team.assignment_count?.value ?? '—' }}</div>
          <div class="note">
            <span
              v-for="(v, k) in team.assignment_count?.by_dev || {}"
              :key="k"
              class="tabular-nums"
            >
              {{ k }} {{ v }}　
            </span>
          </div>
        </n-card>
        <n-card title="一次通过率" style="width: 230px">
          <div class="big stat-value">{{ formatPercent(team.first_pass_rate?.value) }}</div>
          <div class="note tabular-nums">
            {{ team.first_pass_rate?.numerator ?? 0 }} ÷ {{ team.first_pass_rate?.denominator ?? 0 }}
          </div>
        </n-card>
        <n-card title="平均验收轮次" style="width: 230px">
          <div class="big stat-value">
            {{ formatNumber(team.avg_acceptance_rounds?.value) }}
          </div>
          <div class="note tabular-nums">
            样本数 {{ team.avg_acceptance_rounds?.sample_size ?? 0 }}
          </div>
        </n-card>
        <!-- 返工率：轮次维度（打回轮次 ÷ 验收总轮次），
             不是 1 − 一次通过率——一个项目被打回 2 次在这两个口径里算法不同 -->
        <n-card title="返工率" style="width: 230px">
          <div class="big stat-value">{{ formatPercent(team.rework_rate?.value) }}</div>
          <div class="note tabular-nums">
            打回 {{ team.rework_rate?.numerator ?? 0 }} ÷ 总轮次
            {{ team.rework_rate?.denominator ?? 0 }}
          </div>
          <div class="note">轮次维度，不等于 1 − 一次通过率</div>
        </n-card>
        <!-- N 次内通过率：项目队列，分母是期内已通过项目数 -->
        <n-card title="N 次内通过率" style="width: 230px">
          <div class="big stat-value">
            {{ formatPercent(team.within_n_pass_rate?.n2?.value) }}
          </div>
          <div class="note tabular-nums">
            2 次内通过 {{ team.within_n_pass_rate?.n2?.numerator ?? 0 }} ÷
            {{ team.within_n_pass_rate?.n2?.denominator ?? 0 }}
          </div>
          <div class="note tabular-nums">
            3 次内通过 {{ formatPercent(team.within_n_pass_rate?.n3?.value) }}
            （{{ team.within_n_pass_rate?.n3?.numerator ?? 0 }} ÷
            {{ team.within_n_pass_rate?.n3?.denominator ?? 0 }}）
          </div>
        </n-card>
      </n-space>

      <!-- 保存视图：存的是完整的可复现配置（tab + 时间窗口），
           不再只存 {tab} 那种空壳；列表可加载可删除 -->
      <div class="inline-form">
        <div>
          <label class="field-label" for="view-name">保存视图名称</label>
          <n-input
            :input-props="{ id: 'view-name' }"
            v-model:value="viewName"
            placeholder="如：本季度团队看板"
            style="width: 200px"
            maxlength="64"
          />
        </div>
        <n-button :loading="savingView" :disabled="savingView" @click="saveView">
          保存当前视图
        </n-button>
      </div>
      <div class="saved-views">
        <span class="note" style="margin: 0">已存视图：</span>
        <template v-if="savedViews.length">
          <span v-for="v in savedViews" :key="v.id" class="saved-view">
            <n-button text size="small" @click="applyView(v)">{{ v.name }}</n-button>
            <n-tag size="small" :bordered="false">
              {{ v.shared ? '团队' : '我的' }}
            </n-tag>
            <n-button text size="small" @click="removeView(v)">删除</n-button>
          </span>
        </template>
        <span v-else class="note" style="margin: 0">暂无</span>
      </div>
    </div>

    <!-- 个人层：事实清单，无比率无排名 -->
    <div v-else>
      <!-- 成员选择器（原来要手填成员 ID，得先查库才能看） -->
      <div class="inline-form">
        <div>
          <span class="field-label">成员</span>
          <n-select
            aria-label="选成员"
            v-model:value="targetUserId"
            :options="memberOptions"
            filterable
            placeholder="选一个成员"
            style="width: 220px"
          />
        </div>
        <n-button
          type="primary"
          :loading="loadingPersonal"
          :disabled="!targetUserId || loadingPersonal"
          @click="loadPersonal"
        >
          查看事实清单
        </n-button>
      </div>

      <div v-if="personalError" class="retry-bar" role="alert">
        <span>加载失败：{{ errorText(personalError) }}</span>
        <n-button size="small" @click="loadPersonal">重试</n-button>
      </div>

      <div v-if="personal" class="note">
        {{ personal.user?.name }} · 期内接手
        <b class="tabular-nums">{{ personal.counts.assignments }}</b> 次 ·
        在办 <b class="tabular-nums">{{ personal.counts.in_hand }}</b> ·
        归属打回 <b class="tabular-nums">{{ personal.counts.rejects_attributed }}</b> 次
        <span v-if="personal.small_sample">（样本 &lt; 5，只给原始计数）</span>
      </div>
      <vxe-table
        v-if="personal"
        border
        show-overflow="title"
        :data="personal.facts"
        height="320"
        empty-text="这个时间窗口内没有接手或打回事实。"
      >
        <vxe-column field="project_name" title="项目" min-width="200" />
        <vxe-column field="role" title="角色" width="100" />
        <vxe-column
          field="assigned_at"
          title="接手时间"
          min-width="180"
          :formatter="({ cellValue }) => formatDateTime(cellValue)"
        />
        <vxe-column field="in_hand" title="在办" width="80" />
      </vxe-table>
      <div v-else-if="!loadingPersonal" class="note">
        选一个成员后点「查看事实清单」。
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api/index.js'
import { confirm, errorText, notify } from '../feedback.js'
import { formatDateTime, formatNumber, formatPercent } from '../utils/format.js'

const route = useRoute()
const router = useRouter()

/** Tab 与选中的成员写 URL：刷新 / 返回都能回到同一处 */
const tab = computed({
  get: () => (route.query.tab === 'personal' ? 'personal' : 'team'),
  set: (v) => router.replace({ query: { ...route.query, tab: v } }),
})
function setTab(v) {
  tab.value = v
}
const targetUserId = computed({
  get: () => route.query.user || null,
  set: (v) => router.replace({ query: { ...route.query, user: v || undefined } }),
})

const team = ref({})
const meta = reactive({ caliber_version: '', computed_at: '' })
const savedViews = ref([])
const viewName = ref('')
const personal = ref(null)
const personalError = ref(null)
const loading = ref(false)
const loadingPersonal = ref(false)
const savingView = ref(false)
const loadError = ref(null)
const memberOptions = ref([])

async function load() {
  loading.value = true
  try {
    const res = await api.teamMetrics()
    team.value = res
    meta.caliber_version = res.caliber_version
    meta.computed_at = res.computed_at
    loadError.value = null
  } catch (e) {
    loadError.value = e
    notify.error(e)
  } finally {
    loading.value = false
  }
  try {
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    // 视图列表失败不影响看指标
    console.warn('保存视图加载失败', e)
  }
}

function reload() {
  load()
}

/** 成员列表：dev / pm / qa / lead 全部（个人层能看谁由后端权限决定） */
async function loadMembers() {
  try {
    const users = await api.users()
    memberOptions.value = users.map((u) => ({
      label: `${u.name}（${u.role}）`,
      value: u.id,
    }))
  } catch (e) {
    console.warn('成员候选加载失败', e)
  }
}

async function loadPersonal() {
  if (!targetUserId.value || loadingPersonal.value) return
  loadingPersonal.value = true
  personalError.value = null
  try {
    personal.value = await api.personalFacts(targetUserId.value)
  } catch (e) {
    personalError.value = e
    personal.value = null
    notify.error(e)
  } finally {
    loadingPersonal.value = false
  }
}

/** 保存的是完整可复现的配置：tab + 时间窗口 + 选中成员 */
async function saveView() {
  const name = viewName.value.trim()
  if (!name) {
    notify.warning('视图名称不能为空')
    return
  }
  if (savingView.value) return
  savingView.value = true
  try {
    await api.createSavedView({
      name,
      scope: 'metric',
      config: {
        tab: tab.value,
        user: targetUserId.value || undefined,
      },
    })
    viewName.value = ''
    notify.success('视图已保存')
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    notify.error(e)
  } finally {
    savingView.value = false
  }
}

/** 点已存视图：把保存的配置还原回来（不是只改个标签） */
function applyView(v) {
  const cfg = v.config || {}
  const query = { ...route.query }
  if (cfg.tab === 'personal') {
    query.tab = 'personal'
    if (cfg.user) query.user = cfg.user
    else delete query.user
  } else {
    query.tab = 'team'
  }
  router.replace({ query })
  notify.info(`已切到视图「${v.name}」`)
}

async function removeView(v) {
  const ok = await confirm({
    title: '删除保存视图？',
    content: `视图「${v.name}」删除后不可恢复。`,
    positiveText: '删除',
  })
  if (!ok) return
  try {
    await api.deleteSavedView(v.id)
    notify.success('视图已删除')
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    notify.error(e)
  }
}

onMounted(() => {
  load()
  loadMembers()
  if (tab.value === 'personal' && targetUserId.value) loadPersonal()
})
</script>

<style scoped>
.big {
  font-size: 1.625rem;
  font-weight: 600;
}
.inline-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.5rem;
  margin-bottom: 8px;
}
.saved-views {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}
.saved-view {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}
</style>
