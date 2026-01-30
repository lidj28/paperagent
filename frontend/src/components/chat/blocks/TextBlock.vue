<script setup lang="ts">
/**
 * Text Block Component
 * Renders markdown content with streaming support
 */
import { computed, ref, watch } from 'vue'
import { marked } from 'marked'
import type { TextBlock } from '@/types/message'

const props = defineProps<{
  block: TextBlock
  isStreaming?: boolean
}>()

// Configure marked for safe rendering
marked.setOptions({
  breaks: true,
  gfm: true,
})

const renderedContent = computed(() => {
  if (!props.block.content) return ''
  try {
    return marked.parse(props.block.content) as string
  } catch {
    return props.block.content
  }
})

// Streaming cursor animation
const showCursor = computed(() => props.isStreaming && props.block.status === 'streaming')
</script>

<template>
  <div class="text-block" :class="{ streaming: isStreaming }">
    <div class="markdown-content" v-html="renderedContent" />
    <span v-if="showCursor" class="streaming-cursor">▊</span>
  </div>
</template>

<style scoped>
.text-block {
  line-height: 1.6;
  word-wrap: break-word;
}

.markdown-content {
  display: inline;
}

.markdown-content :deep(p) {
  margin: 0 0 0.75em 0;
}

.markdown-content :deep(p:last-child) {
  margin-bottom: 0;
}

.markdown-content :deep(ul),
.markdown-content :deep(ol) {
  margin: 0.5em 0;
  padding-left: 1.5em;
}

.markdown-content :deep(li) {
  margin: 0.25em 0;
}

.markdown-content :deep(blockquote) {
  margin: 0.5em 0;
  padding-left: 1em;
  border-left: 3px solid var(--c-primary);
  color: var(--c-text-muted);
}

.markdown-content :deep(a) {
  color: var(--c-primary);
  text-decoration: none;
}

.markdown-content :deep(a:hover) {
  text-decoration: underline;
}

.markdown-content :deep(strong) {
  font-weight: 600;
  color: var(--c-text-main);
}

.markdown-content :deep(em) {
  font-style: italic;
}

.markdown-content :deep(hr) {
  border: none;
  border-top: 1px solid var(--c-border);
  margin: 1em 0;
}

.markdown-content :deep(table) {
  width: 100%;
  border-collapse: collapse;
  margin: 0.5em 0;
  font-size: 0.9em;
}

.markdown-content :deep(th),
.markdown-content :deep(td) {
  padding: 8px 12px;
  border: 1px solid var(--c-border);
  text-align: left;
}

.markdown-content :deep(th) {
  background: var(--bg-card);
  font-weight: 600;
}

.markdown-content :deep(tr:nth-child(even)) {
  background: var(--bg-card);
}

/* Inline code */
.markdown-content :deep(code:not(pre code)) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  padding: 0.15em 0.4em;
  border-radius: 3px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.9em;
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
