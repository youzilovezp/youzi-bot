<script setup>
/**
 * 筛选条：项目名称 / 负责人 / 空间。
 *
 * 顶部 KPI 卡是快捷筛选（偏离进度 → status=偏离进度），这里是精确筛选；
 * 两套条件叠加，URL 是唯一真相（读写都在父组件的 computed 里）。
 */
import YzButton from '../../components/ui/YzButton.vue'
import YzFilterBar from '../../components/ui/YzFilterBar.vue'
import YzInput from '../../components/ui/YzInput.vue'
import YzSelect from '../../components/ui/YzSelect.vue'

defineProps({
  nameFilter: { type: String, default: null },
  pmFilter: { type: [String, Number], default: null },
  spaceFilter: { type: String, default: null },
  pmOptions: { type: Array, default: () => [] },
  spaceOptions: { type: Array, default: () => [] },
  /** 当前筛选命中的行数（顶部数字是全部项目的数，别混） */
  hitCount: { type: Number, default: 0 },
  /** 有筛选时可一键清除 */
  hasActiveFilters: { type: Boolean, default: false },
})

const emit = defineEmits([
  'update:nameFilter',
  'update:pmFilter',
  'update:spaceFilter',
  'clear',
])
</script>

<template>
  <div class="yz-filter-card yz-filters" role="search" aria-label="项目筛选">
    <YzFilterBar>
      <div class="yz-filter-item">
        <label class="yz-filter-item__label" for="projects-filter-name">项目名称</label>
        <div class="yz-filter-item__control filter-name-input">
          <YzInput
            id="projects-filter-name"
            aria-label="按项目名称筛选（模糊）"
            :model-value="nameFilter || ''"
            clearable
            placeholder="输入名称片段"
            @update:model-value="emit('update:nameFilter', $event || null)"
          />
        </div>
      </div>

      <div class="yz-filter-item">
        <span class="yz-filter-item__label">负责人</span>
        <!-- 下拉宽度挂在包裹层：YzSelect 的根是 Reka 的 Root（不渲染 DOM），
             class 落不到可见的触发器上。 -->
        <div class="yz-filter-item__control filter-pm-select">
          <YzSelect
            aria-label="按负责人筛选"
            :model-value="pmFilter"
            :options="pmOptions"
            clearable
            filterable
            placeholder="全部负责人"
            @update:model-value="emit('update:pmFilter', $event)"
          />
        </div>
      </div>

      <div class="yz-filter-item">
        <span class="yz-filter-item__label">空间</span>
        <div class="yz-filter-item__control filter-space-select">
          <YzSelect
            aria-label="按空间筛选"
            :model-value="spaceFilter"
            :options="spaceOptions"
            clearable
            placeholder="全部空间"
            @update:model-value="emit('update:spaceFilter', $event)"
          />
        </div>
      </div>

      <div class="yz-filter-bar__spacer"></div>

      <div class="yz-filters-hint">
        <span class="yz-note yz-note--inline">
          共 {{ hitCount }} 个项目符合当前筛选 · 顶部数字是全部项目的数
        </span>
        <YzButton v-if="hasActiveFilters" size="sm" variant="ghost" @click="emit('clear')">
          清除筛选
        </YzButton>
      </div>
    </YzFilterBar>
  </div>
</template>

<style scoped>
.yz-filters {
  margin-bottom: 1rem;
}
/* 骨架（标签在上、控件在下、窄屏换行）由全局 .yz-filter-bar / .yz-filter-item 提供，
   这里只留本页控件的具体宽度。 */
.filter-name-input {
  width: 12rem;
  max-width: 100%;
}
.filter-pm-select {
  width: 10.5rem;
  max-width: 100%;
}
.filter-space-select {
  width: 12rem;
  max-width: 100%;
}
.yz-filters-hint {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-left: auto;
}
.yz-note--inline {
  margin: 0;
}
@media (max-width: 768px) {
  .filter-name-input,
  .filter-pm-select,
  .filter-space-select {
    flex: 1 1 12rem;
    width: auto;
  }
  .yz-filters-hint {
    margin-left: 0;
  }
}
</style>
