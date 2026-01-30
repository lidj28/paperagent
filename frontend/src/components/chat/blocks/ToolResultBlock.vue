<script setup lang="ts">
/**
 * Tool Result Block Component
 * Displays the result of a tool execution
 */
import { computed } from 'vue'
import type { ToolResultBlock } from '@/types/message'

const props = defineProps<{
  block: ToolResultBlock
  isStreaming?: boolean
}>()

// Format content for display
const formattedContent = computed(() => {
  const content = props.block.content
  if (typeof content === 'string') {
    return content
  }
  try {
    return JSON.stringify(content, null, 2)
  } catch {
    return String(content)
  }
})

// Truncate long content
const isLong = computed(() => formattedContent.value.length > 500)
const truncatedContent = computed(() => {
  if (!isLong.value) return formattedContent.value
  return formattedContent.value.slice(0, 500) + '...'
})
</script>

<template>
  <div class="tool-result-block" :class="{ error: block.isError }">
    <div class="result-header">
      <div class="result-info">
        <span class="material-symbols-outlined icon">
          {{ block.isError ? 'error' : 'check_circle' }}
        </span>
        <span class="tool-name">{{ block.toolName }}</span>
        <span class="result-label">{{ block.isError ? '执行失败' : '执行结果' }}</span>
      </div>
    </div>
    <div class="result-content">
      <pre>{{ truncatedContent }}</pre>
    </div>
  </div>
</template>

<style scoped>
.tool-result-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid #27ae60;
  margin: 0.75em 0;
  overflow: hidden;
}

.tool-result-block.error {
  border-left-color: #e74c3c;
}

.result-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 14px;
  border-bottom: 1px solid var(--c-border);
}

.result-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon {
  font-size: 16px;
  color: #27ae60;
}

.tool-result-block.error .icon {
  color: #e74c3c;
}

.tool-name {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  font-family: 'Fira Code', monospace;
}

.result-label {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.result-content {
  padding: 12px 14px;
  background: var(--bg-main);
  max-height: 300px;
  overflow-y: auto;
}

.result-content pre {
  margin: 0;
  font-family: 'Fira Code', monospace;
  font-size: 0.8rem;
  line-height: 1.5;
  white-space: pre-wrap;
  word-wrap: break-word;
  color: var(--c-text-main);
}

.tool-result-block.error .result-content pre {
  color: #e74c3c;
}
</style>
