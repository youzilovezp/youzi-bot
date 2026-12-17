<template>
  <div>
    <h2>度量</h2>
    <div class="note">
      团队层出比率，个人层只出事实清单（不出比率、不排名）。
      口径版本 <b>{{ meta.caliber_version || '—' }}</b>，计算时间 {{ meta.computed_at || '—' }}。
    </div>

    <n-space style="margin-bottom: 12px">
      <n-button :type="tab === 'team' ? 'primary' : 'default'" @click="tab = 'team'">
        团队层
      </n-button>
      <n-button :type="tab === 'personal' ? 'primary' : 'default'" @click="tab = 'personal'">
        个人层
      </n-button>
      <n-button @click="load">刷新</n-button>
    </n-space>

    <!-- 团队层：三个指标 -->
    <div v-if="tab === 'team'">
      <n-space style="margin-bottom: 12px">
        <n-card title="接手数" style="width: 220px">
          <div class="big">{{ team.assignment_count?.value ?? '—' }}</div>
          <div class="note">
            <span v-for="(v, k) in team.assignment_count?.by_dev || {}" :key="k">
              {{ k }} {{ v }}　
            </span>
          </div>
        </n-card>
        <n-card title="一次通过率" style="width: 220px">
          <div class="big">
            {{ team.first_pass_rate?.value == null
              ? '—'
              : (team.first_pass_rate.value * 100).toFixed(1) + '%' }}
          </div>
          <div class="note">
            {{ team.first_pass_rate?.numerator ?? 0 }} ÷ {{ team.first_pass_rate?.denominator ?? 0 }}
          </div>
        </n-card>
        <n-card title="平均验收轮次" style="width: 220px">
          <div class="big">
            {{ team.avg_acceptance_rounds?.value == null
              ? '—'
              : team.avg_acceptance_rounds.value.toFixed(1) }}
          </div>
          <div class="note">样本数 {{ team.avg_acceptance_rounds?.sample_size ?? 0 }}</div>
        </n-card>
      </n-space>

      <n-space style="margin-bottom: 8px">
        <n-input v-model:value="viewName" placeholder="保存视图名称" style="width: 200px" />
        <n-button @click="saveView">保存当前视图</n-button>
      </n-space>
      <div class="note">
        已存视图：
        <span v-for="v in savedViews" :key="v.id" style="margin-right: 8px">
          {{ v.name }}（{{ v.scope }}）
        </span>
        <span v-if="!savedViews.length">暂无</span>
      </div>
    </div>

    <!-- 个人层：事实清单，无比率无排名 -->
    <div v-else>
      <n-space style="margin-bottom: 8px">
        <n-input v-model:value="targetUserId" placeholder="成员 ID" style="width: 260px" />
        <n-button type="primary" @click="loadPersonal">查看事实清单</n-button>
      </n-space>
      <div v-if="personal" class="note">
        {{ personal.user?.name }} · 期内接手 {{ personal.counts.assignments }} 次 ·
        在办 {{ personal.counts.in_hand }} ·
        归属打回 {{ personal.counts.rejects_attributed }} 次
        <span v-if="personal.small_sample">（样本 &lt; 5，只给原始计数）</span>
      </div>
      <vxe-table
        v-if="personal"
        border
        show-overflow="title"
        :data="personal.facts"
        height="320"
      >
        <vxe-column field="project_name" title="项目" min-width="200" />
        <vxe-column field="role" title="角色" width="100" />
        <vxe-column field="assigned_at" title="接手时间" min-width="180" />
        <vxe-column field="in_hand" title="在办" width="80" />
      </vxe-table>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import api from '../api/index.js'

const tab = ref('team')
const team = ref({})
const meta = reactive({ caliber_version: '', computed_at: '' })
const savedViews = ref([])
const viewName = ref('')
const targetUserId = ref('')
const personal = ref(null)

async function load() {
  try {
    team.value = await api.teamMetrics()
    meta.caliber_version = team.value.caliber_version
    meta.computed_at = team.value.computed_at
  } catch (e) {
    console.error(e)
  }
  try {
    savedViews.value = await api.savedViews('metric')
  } catch (e) {
    console.error(e)
  }
}

async function loadPersonal() {
  if (!targetUserId.value) return
  try {
    personal.value = await api.personalFacts(targetUserId.value)
  } catch (e) {
    alert(String(e.message || e))
  }
}

async function saveView() {
  if (!viewName.value.trim()) return
  try {
    await api.createSavedView({
      name: viewName.value.trim(),
      scope: 'metric',
      config: { tab: tab.value },
    })
    viewName.value = ''
    await load()
  } catch (e) {
    alert(String(e.message || e))
  }
}

onMounted(load)
</script>

<style scoped>
.big {
  font-size: 26px;
  font-weight: 600;
}
</style>
