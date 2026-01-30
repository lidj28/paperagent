<script setup lang="ts">
/**
 * Image Block Component
 * Displays image content with loading state and lightbox
 */
import { ref } from 'vue'
import type { ImageBlock } from '@/types/message'

defineProps<{
  block: ImageBlock
  isStreaming?: boolean
}>()

const isLoaded = ref(false)
const hasError = ref(false)
const isExpanded = ref(false)
</script>

<template>
  <div class="image-block" :class="{ expanded: isExpanded }">
    <div v-if="!isLoaded && !hasError" class="image-loading">
      <span class="material-symbols-outlined">image</span>
      <span>加载中...</span>
    </div>

    <div v-if="hasError" class="image-error">
      <span class="material-symbols-outlined">broken_image</span>
      <span>图片加载失败</span>
    </div>

    <img
      v-show="isLoaded && !hasError"
      :src="block.url"
      :alt="block.alt || ''"
      :width="block.width"
      :height="block.height"
      class="image-content"
      @load="isLoaded = true"
      @error="hasError = true"
      @click="isExpanded = !isExpanded"
    />

    <!-- Lightbox overlay -->
    <div v-if="isExpanded" class="lightbox" @click="isExpanded = false">
      <img :src="block.url" :alt="block.alt || ''" class="lightbox-image" />
    </div>
  </div>
</template>

<style scoped>
.image-block {
  margin: 0.75em 0;
  position: relative;
}

.image-content {
  max-width: 100%;
  max-height: 400px;
  border-radius: 8px;
  cursor: zoom-in;
  transition: transform 0.2s ease;
}

.image-content:hover {
  transform: scale(1.01);
}

.image-loading,
.image-error {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 20px;
  background: var(--bg-card);
  border: 1px dashed var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.image-loading .material-symbols-outlined,
.image-error .material-symbols-outlined {
  font-size: 24px;
}

.image-loading .material-symbols-outlined {
  animation: pulse 1.5s ease-in-out infinite;
}

.lightbox {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  cursor: zoom-out;
}

.lightbox-image {
  max-width: 90vw;
  max-height: 90vh;
  object-fit: contain;
}

@keyframes pulse {
  0%, 100% { opacity: 0.5; }
  50% { opacity: 1; }
}
</style>
