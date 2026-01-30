<script setup lang="ts">
/**
 * Error Block Component
 * Displays error messages with optional retry
 */
import type { ErrorBlock } from '@/types/message'

const props = defineProps<{
  block: ErrorBlock
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  retry: []
}>()
</script>

<template>
  <div class="error-block">
    <div class="error-header">
      <span class="material-symbols-outlined icon">error</span>
      <span class="error-title">出错了</span>
      <span v-if="block.code" class="error-code">{{ block.code }}</span>
    </div>
    <div class="error-content">
      {{ block.content }}
    </div>
    <div v-if="block.retryable" class="error-actions">
      <button class="btn-retry" @click="emit('retry')">
        <span class="material-symbols-outlined">refresh</span>
        重试
      </button>
    </div>
  </div>
</template>

<style scoped>
.error-block {
  background: rgba(231, 76, 60, 0.1);
  border: 1px solid rgba(231, 76, 60, 0.3);
  border-left: 3px solid #e74c3c;
  margin: 0.75em 0;
  overflow: hidden;
}

.error-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid rgba(231, 76, 60, 0.2);
}

.icon {
  font-size: 18px;
  color: #e74c3c;
}

.error-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: #e74c3c;
}

.error-code {
  font-size: 0.75rem;
  padding: 2px 6px;
  background: rgba(231, 76, 60, 0.2);
  color: #e74c3c;
  font-family: 'Fira Code', monospace;
}

.error-content {
  padding: 12px 14px;
  font-size: 0.85rem;
  line-height: 1.5;
  color: var(--c-text-main);
}

.error-actions {
  display: flex;
  justify-content: flex-end;
  padding: 10px 14px;
  border-top: 1px solid rgba(231, 76, 60, 0.2);
}

.btn-retry {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: #e74c3c;
  border: none;
  color: #fff;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-retry:hover {
  background: #c0392b;
}

.btn-retry .material-symbols-outlined {
  font-size: 18px;
}
</style>
