<script setup lang="ts">
/**
 * Thinking Block Component
 * Collapsible AI reasoning/thinking process display
 */
import { ref, computed } from 'vue'
import type { ThinkingBlock } from '@/types/message'

const props = defineProps<{
  block: ThinkingBlock
  isStreaming?: boolean
}>()

const collapsed = ref(props.block.collapsed ?? false)

// Format duration
const formattedDuration = computed(() => {
  if (!props.block.duration) return null
  if (props.block.duration < 1000) {
    return `${props.block.duration}ms`
  }
  return `${(props.block.duration / 1000).toFixed(1)}s`
})

// Truncated preview for collapsed state
const preview = computed(() => {
  const text = props.block.content
  if (text.length <= 100) return text
  return text.slice(0, 100) + '...'
})
</script>

<template>
  <div class="thinking-block" :class="{ collapsed, streaming: isStreaming }">
    <div class="thinking-header" @click="collapsed = !collapsed">
      <div class="header-left">
        <span class="material-symbols-outlined icon">psychology</span>
        <span class="label">思考过程</span>
        <span v-if="formattedDuration" class="duration">{{ formattedDuration }}</span>
      </div>
      <button class="toggle-btn">
        <span class="material-symbols-outlined">
          {{ collapsed ? 'expand_more' : 'expand_less' }}
        </span>
      </button>
    </div>

    <div v-if="collapsed" class="thinking-preview">
      {{ preview }}
    </div>

    <div v-else class="thinking-content">
      <pre>{{ block.content }}</pre>
      <span v-if="isStreaming && block.status === 'streaming'" class="cursor">▊</span>
    </div>
  </div>
</template>

<style scoped>
.thinking-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid #9b59b6;
  margin: 0.75em 0;
  overflow: hidden;
}

.thinking-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  cursor: pointer;
  user-select: none;
  transition: background 0.2s ease;
}

.thinking-header:hover {
  background: var(--bg-main);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon {
  font-size: 18px;
  color: #9b59b6;
}

.label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.duration {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  padding: 2px 6px;
  background: var(--bg-main);
  border-radius: 3px;
}

.toggle-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  display: flex;
  align-items: center;
}

.toggle-btn:hover {
  color: var(--c-primary);
}

.thinking-preview {
  padding: 0 14px 10px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
  font-style: italic;
}

.thinking-content {
  padding: 12px 14px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-main);
  max-height: 400px;
  overflow-y: auto;
}

.thinking-content pre {
  margin: 0;
  font-family: inherit;
  font-size: 0.85rem;
  line-height: 1.6;
  white-space: pre-wrap;
  word-wrap: break-word;
  color: var(--c-text-muted);
}

.cursor {
  color: #9b59b6;
  animation: blink 1s step-end infinite;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
</style>
