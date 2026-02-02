<script setup lang="ts">
/**
 * Text Block Component
 * Renders markdown content with full features via MarkdownRenderer
 * Uses CSS max-height for collapse (never truncates source to avoid breaking code fences)
 */
import { computed, ref } from 'vue'
import type { TextBlock } from '@/types/message'
import MarkdownRenderer from '../MarkdownRenderer.vue'

const props = defineProps<{
  block: TextBlock
  isStreaming?: boolean
  /** Max lines before auto-collapse (default: 80) */
  maxLines?: number
}>()

const MAX_LINES = props.maxLines ?? 80
const expanded = ref(false)

// Streaming cursor visibility
const showCursor = computed(() => props.isStreaming && props.block.status === 'streaming')

// Check if content is long enough to collapse
const lineCount = computed(() => (props.block.content || '').split('\n').length)
const shouldCollapse = computed(() => lineCount.value > MAX_LINES && !props.isStreaming)

// Always pass the FULL content to MarkdownRenderer (no source truncation)
const displayContent = computed(() => props.block.content || '')

function toggleExpand() {
  expanded.value = !expanded.value
}
</script>

<template>
  <div class="text-block" :class="{ streaming: isStreaming, collapsed: shouldCollapse && !expanded }">
    <div class="text-content">
      <MarkdownRenderer
        :content="displayContent"
        :is-streaming="isStreaming && block.status === 'streaming'"
      />
    </div>
    <span v-if="showCursor" class="streaming-cursor"></span>

    <!-- Expand/Collapse button for long content -->
    <div v-if="shouldCollapse" class="expand-control">
      <button class="expand-btn" @click="toggleExpand">
        <span class="material-symbols-outlined">
          {{ expanded ? 'expand_less' : 'expand_more' }}
        </span>
        <span>{{ expanded ? 'Show less' : `Show all (${lineCount} lines)` }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.text-block {
  line-height: 1.6;
  word-wrap: break-word;
}

/* Collapsed: use CSS max-height instead of source truncation */
.text-block.collapsed {
  position: relative;
}

.text-block.collapsed .text-content {
  max-height: 600px;
  overflow: hidden;
}

.text-block.collapsed::after {
  content: '';
  position: absolute;
  bottom: 32px;
  left: 0;
  right: 0;
  height: 80px;
  background: linear-gradient(transparent, var(--bg-panel));
  pointer-events: none;
}

/* Streaming cursor - minimal typing indicator */
.streaming-cursor {
  display: inline-block;
  width: 1px;
  height: 1em;
  background: var(--c-text-muted);
  opacity: 0.4;
  margin-left: 1px;
  vertical-align: text-bottom;
  animation: cursorFade 1s ease-in-out infinite;
}

@keyframes cursorFade {
  0%, 100% { opacity: 0.4; }
  50% { opacity: 0.1; }
}

/* Expand control */
.expand-control {
  display: flex;
  justify-content: center;
  padding-top: 8px;
}

.expand-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: var(--bg-card);
  border: var(--border-base);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.expand-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary-dim);
  background: var(--c-primary-dim);
}

.expand-btn .material-symbols-outlined {
  font-size: 18px;
}
</style>
