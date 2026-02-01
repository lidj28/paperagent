<script setup lang="ts">
/**
 * Terminal Block Component
 * Renders terminal output with ANSI color code support
 */
import { computed, ref } from 'vue'
import { parseAnsi, stripAnsi } from '@/utils/ansi'

const props = defineProps<{
  /** Raw terminal output (with ANSI codes) */
  content: string
  /** Block title/label */
  title?: string
  /** Whether currently streaming */
  isStreaming?: boolean
  /** Max height in px (default: 400) */
  maxHeight?: number
}>()

const expanded = ref(true)
const copySuccess = ref(false)

// Parse content with ANSI codes
const parsedContent = computed(() => parseAnsi(props.content || ''))

// Line count
const lineCount = computed(() => (props.content || '').split('\n').length)

// Copy content
async function copyContent() {
  try {
    await navigator.clipboard.writeText(stripAnsi(props.content || ''))
    copySuccess.value = true
    setTimeout(() => copySuccess.value = false, 2000)
  } catch (e) {
    console.error('Failed to copy:', e)
  }
}
</script>

<template>
  <div class="terminal-block" :class="{ streaming: isStreaming }">
    <!-- Header -->
    <div class="terminal-header">
      <div class="header-left">
        <span class="material-symbols-outlined icon">terminal</span>
        <span class="title">{{ title || 'Terminal' }}</span>
        <span class="line-count">{{ lineCount }} lines</span>
      </div>
      <div class="header-actions">
        <button class="action-btn" :title="expanded ? 'Collapse' : 'Expand'" @click="expanded = !expanded">
          <span class="material-symbols-outlined">{{ expanded ? 'expand_less' : 'expand_more' }}</span>
        </button>
        <button class="action-btn" title="Copy" @click="copyContent">
          <span class="material-symbols-outlined">{{ copySuccess ? 'check' : 'content_copy' }}</span>
        </button>
      </div>
    </div>

    <!-- Terminal content -->
    <div
      v-show="expanded"
      class="terminal-content"
      :style="{ maxHeight: `${maxHeight || 400}px` }"
      v-html="parsedContent"
    />

    <!-- Streaming cursor -->
    <div v-if="isStreaming && expanded" class="streaming-indicator">
      <span class="cursor">▊</span>
    </div>
  </div>
</template>

<style scoped>
.terminal-block {
  background: #0d1117;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
  font-family: 'Fira Code', 'JetBrains Mono', Consolas, monospace;
}

.terminal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: #161b22;
  border-bottom: 1px solid #30363d;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon {
  font-size: 16px;
  color: #7ee787;
}

.title {
  font-size: 0.85rem;
  font-weight: 500;
  color: #c9d1d9;
}

.line-count {
  font-size: 0.75rem;
  color: #6e7681;
}

.header-actions {
  display: flex;
  gap: 4px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  background: transparent;
  border: none;
  border-radius: 4px;
  color: #6e7681;
  cursor: pointer;
  transition: all 0.15s;
}

.action-btn:hover {
  background: #21262d;
  color: #c9d1d9;
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

.terminal-content {
  padding: 12px 14px;
  font-size: 0.85rem;
  line-height: 1.5;
  color: #c9d1d9;
  overflow: auto;
  white-space: pre-wrap;
  word-wrap: break-word;
}

.streaming-indicator {
  padding: 0 14px 12px;
}

.cursor {
  color: #58a6ff;
  animation: blink 1s step-end infinite;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

/* ANSI Color Classes */
.terminal-content :deep(.ansi-bold) { font-weight: bold; }
.terminal-content :deep(.ansi-dim) { opacity: 0.7; }
.terminal-content :deep(.ansi-italic) { font-style: italic; }
.terminal-content :deep(.ansi-underline) { text-decoration: underline; }

/* Standard colors */
.terminal-content :deep(.ansi-black) { color: #484f58; }
.terminal-content :deep(.ansi-red) { color: #f85149; }
.terminal-content :deep(.ansi-green) { color: #7ee787; }
.terminal-content :deep(.ansi-yellow) { color: #d29922; }
.terminal-content :deep(.ansi-blue) { color: #58a6ff; }
.terminal-content :deep(.ansi-magenta) { color: #bc8cff; }
.terminal-content :deep(.ansi-cyan) { color: #39c5cf; }
.terminal-content :deep(.ansi-white) { color: #c9d1d9; }

/* Bright colors */
.terminal-content :deep(.ansi-bright-black) { color: #6e7681; }
.terminal-content :deep(.ansi-bright-red) { color: #ff7b72; }
.terminal-content :deep(.ansi-bright-green) { color: #aff5b4; }
.terminal-content :deep(.ansi-bright-yellow) { color: #e3b341; }
.terminal-content :deep(.ansi-bright-blue) { color: #79c0ff; }
.terminal-content :deep(.ansi-bright-magenta) { color: #d2a8ff; }
.terminal-content :deep(.ansi-bright-cyan) { color: #56d4dd; }
.terminal-content :deep(.ansi-bright-white) { color: #f0f6fc; }

/* Background colors */
.terminal-content :deep(.ansi-bg-black) { background: #484f58; }
.terminal-content :deep(.ansi-bg-red) { background: #f85149; color: #0d1117; }
.terminal-content :deep(.ansi-bg-green) { background: #7ee787; color: #0d1117; }
.terminal-content :deep(.ansi-bg-yellow) { background: #d29922; color: #0d1117; }
.terminal-content :deep(.ansi-bg-blue) { background: #58a6ff; color: #0d1117; }
.terminal-content :deep(.ansi-bg-magenta) { background: #bc8cff; color: #0d1117; }
.terminal-content :deep(.ansi-bg-cyan) { background: #39c5cf; color: #0d1117; }
.terminal-content :deep(.ansi-bg-white) { background: #c9d1d9; color: #0d1117; }

/* Light theme */
[data-theme="light"] .terminal-block {
  background: #f6f8fa;
  border-color: #d0d7de;
}

[data-theme="light"] .terminal-header {
  background: #f0f3f6;
  border-bottom-color: #d0d7de;
}

[data-theme="light"] .icon { color: #1a7f37; }
[data-theme="light"] .title { color: #24292f; }
[data-theme="light"] .line-count { color: #656d76; }
[data-theme="light"] .action-btn { color: #656d76; }
[data-theme="light"] .action-btn:hover { background: #eaeef2; color: #24292f; }
[data-theme="light"] .terminal-content { color: #24292f; }
[data-theme="light"] .cursor { color: #0969da; }

/* Light theme ANSI colors */
[data-theme="light"] .terminal-content :deep(.ansi-black) { color: #24292f; }
[data-theme="light"] .terminal-content :deep(.ansi-red) { color: #cf222e; }
[data-theme="light"] .terminal-content :deep(.ansi-green) { color: #1a7f37; }
[data-theme="light"] .terminal-content :deep(.ansi-yellow) { color: #9a6700; }
[data-theme="light"] .terminal-content :deep(.ansi-blue) { color: #0969da; }
[data-theme="light"] .terminal-content :deep(.ansi-magenta) { color: #8250df; }
[data-theme="light"] .terminal-content :deep(.ansi-cyan) { color: #1b7c83; }
[data-theme="light"] .terminal-content :deep(.ansi-white) { color: #6e7781; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-black) { color: #57606a; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-red) { color: #a40e26; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-green) { color: #116329; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-yellow) { color: #7d4e00; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-blue) { color: #0550ae; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-magenta) { color: #6639ba; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-cyan) { color: #136061; }
[data-theme="light"] .terminal-content :deep(.ansi-bright-white) { color: #24292f; }

/* Light theme backgrounds */
[data-theme="light"] .terminal-content :deep(.ansi-bg-black) { background: #24292f; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-red) { background: #cf222e; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-green) { background: #1a7f37; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-yellow) { background: #9a6700; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-blue) { background: #0969da; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-magenta) { background: #8250df; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-cyan) { background: #1b7c83; color: #fff; }
[data-theme="light"] .terminal-content :deep(.ansi-bg-white) { background: #f6f8fa; color: #24292f; }
</style>
