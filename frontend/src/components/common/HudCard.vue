<script setup lang="ts">
defineProps<{
  hoverable?: boolean
  padding?: number
}>()
</script>

<template>
  <div class="hud-card" :style="{ padding: padding ? `${padding}px` : undefined }">
    <slot />
  </div>
</template>
