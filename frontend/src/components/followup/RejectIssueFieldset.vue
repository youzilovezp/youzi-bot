<template>
  <!--
    判打回表单里的一条问题。

    抽出来是因为「一条问题」本身就是一整块表单（标题 + 三个下拉 + 细节 + 就地报错），
    放在主弹窗里会让它跟草稿存取、提交校验混成一团；这里只管渲染与往外报值。

    排版是「有标签的网格」而不是「一行塞五个控件」：
    三个下拉**没有标签**时用户看到「P2 · 一般 | 研发（代码/实现）| 默认是这版的负责人」
    根本不知道哪个是哪个；输入框 min-width 220px 还会把整行挤到换行。
  -->
  <fieldset class="issue" :aria-invalid="error ? 'true' : undefined">
    <legend class="sr-only">问题 {{ index + 1 }}</legend>

    <div class="issue-head">
      <label class="yz-field-label yz-field-label--required" :for="`issue-title-${index}`">
        问题 {{ index + 1 }}
      </label>
      <YzButton
        v-if="removable"
        variant="ghost"
        class="issue-remove"
        @click="$emit('remove', index)"
      >
        删掉这条
      </YzButton>
    </div>

    <!-- 宽度挂在包裹层：YzInput 是 inheritAttrs:false 的自持原语，
         传进去的 class 不会落到任何元素上（它只透传非 class/style 属性到内部输入框）。 -->
    <div class="issue-title">
      <YzInput
        :id="`issue-title-${index}`"
        v-model="issue.title"
        placeholder="一句话说清是什么问题"
        :maxlength="200"
        aria-required="true"
        :status="error ? 'error' : undefined"
        @update:model-value="$emit('clear-error', index)"
      />
    </div>

    <div class="issue-grid">
      <div class="issue-cell">
        <span class="yz-field-label">严重度</span>
        <YzSelect
          v-model="issue.severity"
          :options="severityOptions"
          aria-label="有多严重"
        />
      </div>
      <div class="issue-cell">
        <span class="yz-field-label">责任归属</span>
        <YzSelect
          v-model="issue.responsibility"
          :options="responsibilityOptions"
          aria-label="问题出在谁身上"
        />
      </div>
      <div v-if="assigneeOptions.length" class="issue-cell">
        <span class="yz-field-label">谁来做</span>
        <YzSelect
          v-model="issue.assignee_id"
          :options="assigneeOptions"
          placeholder="默认是这版的负责人"
          aria-label="谁来做"
          clearable
        />
      </div>
    </div>

    <!-- 问题详情（follow_up.detail）：复现步骤 / 补充说明，可选 -->
    <div class="issue-detail">
      <label class="yz-field-label" :for="`issue-detail-${index}`">细节</label>
      <YzInput
        :id="`issue-detail-${index}`"
        v-model="issue.detail"
        type="textarea"
        placeholder="复现步骤、环境、期望结果"
        :autosize="{ minRows: 1, maxRows: 4 }"
      />
    </div>

    <p v-if="error" class="yz-field__error" role="alert">{{ error }}</p>
  </fieldset>
</template>

<script setup>
import YzButton from '../ui/YzButton.vue'
import YzInput from '../ui/YzInput.vue'
import YzSelect from '../ui/YzSelect.vue'

defineProps({
  /** 这一条问题的表单对象（父组件 reactive 数组里的一项，直接改字段） */
  issue: { type: Object, required: true },
  index: { type: Number, required: true },
  error: { type: String, default: '' },
  /** 只剩一条时不给「删掉这条」：删光就没有问题可登记了 */
  removable: { type: Boolean, default: true },
  severityOptions: { type: Array, default: () => [] },
  responsibilityOptions: { type: Array, default: () => [] },
  assigneeOptions: { type: Array, default: () => [] },
})

defineEmits(['remove', 'clear-error'])
</script>

<style scoped>
.issue {
  border: 0;
  border-top: 1px solid var(--yz-line);
  padding: 0.75rem 0 0;
  margin: 0.875rem 0 0;
}
.issue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.375rem;
}
.issue-remove { flex: none; }
.issue-title { width: 100%; }
.issue-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.625rem;
  margin-top: 0.625rem;
}
.issue-cell {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  min-width: 0;
}
.issue-detail {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  margin-top: 0.625rem;
}
@media (max-width: 640px) {
  .issue-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
