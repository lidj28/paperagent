<script setup lang="ts">
/**
 * Text Block Component
 * Renders markdown content with full features via MarkdownRenderer
 */
import { computed } from 'vue'
import type { TextBlock } from '@/types/message'
import MarkdownRenderer from '../MarkdownRenderer.vue'

const props = defineProps<{
  block: TextBlock
  isStreaming?: boolean
}>()

// Streaming cursor visibility
const showCursor = computed(() => props.isStreaming && props.block.status === 'streaming')
</script>

<template>
  <div class="text-block" :class="{ streaming: isStreaming }">
    <MarkdownRenderer
      :content="block.content || ''"
      :is-streaming="isStreaming && block.status === 'streaming'"
    />
    <span v-if="showCursor" class="streaming-cursor">▊</span>
  </div>
</template>

<style scoped>
.text-block {
  line-height: 1.6;
  word-wrap: break-word;
}

/* Streaming cursor */
.streaming-cursor {
  display: inline-block;
  color: var(--c-primary);
  animation: blink 1s step-end infinite;
  margin-left: 2px;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
</style>
