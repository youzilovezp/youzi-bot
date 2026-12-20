<template>
  <div class="empty-state" role="status">
    <div class="empty-state-icon" aria-hidden="true">
      <svg
        viewBox="0 0 20 20"
        width="20"
        height="20"
        fill="none"
        stroke="currentColor"
        stroke-width="1.5"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="M3.5 5.2A1.7 1.7 0 0 1 5.2 3.5h2.3l1.4 1.8h5.9a1.7 1.7 0 0 1 1.7 1.7v6.8a1.7 1.7 0 0 1-1.7 1.7H5.2a1.7 1.7 0 0 1-1.7-1.7z" />
      </svg>
    </div>
    <p class="empty-state-title">{{ title }}</p>
    <p v-if="description" class="empty-state-desc">{{ description }}</p>
    <n-button v-if="actionLabel" size="small" @click="$emit('action')">
      {{ actionLabel }}
    </n-button>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, default: '' },
  description: { type: String, default: '' },
  actionLabel: { type: String, default: '' },
})
defineEmits(['action'])
</script>
