<script setup lang="ts">
/**
 * Code Output Block Component
 * Renders code execution results with terminal-style output
 * Supports stdout, stderr, exit code display, and ANSI color codes
 */
import { computed, ref } from 'vue'
import type { CodeOutputBlock } from '@/types/message'
import { parseAnsi, stripAnsi } from '@/utils/ansi'

const props = defineProps<{
  block: CodeOutputBlock
  isStreaming?: boolean
}>()

const showCode = ref(false)
const copySuccess = ref(false)

// Language icon/label mapping
const langInfo = computed(() => {
  const lang = props.block.language?.toLowerCase() || 'code'
  switch (lang) {
    case 'python': return { icon: 'code', label: 'Python' }
    case 'javascript': case 'js': return { icon: 'javascript', label: 'JavaScript' }
    case 'typescript': case 'ts': return { icon: 'code', label: 'TypeScript' }
    case 'shell': case 'bash': case 'sh': return { icon: 'terminal', label: 'Shell' }
    case 'sql': return { icon: 'database', label: 'SQL' }
    default: return { icon: 'code', label: lang.charAt(0).toUpperCase() + lang.slice(1) }
  }
})

// Execution status
const status = computed(() => {
  if (props.isStreaming) return 'running'
  if (props.block.exitCode === 0) return 'success'
  if (props.block.exitCode !== undefined && props.block.exitCode !== 0) return 'error'
  return 'unknown'
})

// Status icon
const statusIcon = computed(() => {
  switch (status.value) {
    case 'running': return 'sync'
    case 'success': return 'check_circle'
    case 'error': return 'error'
    default: return 'help'
  }
})

// Has any output
const hasOutput = computed(() => {
  return (props.block.stdout?.length || 0) > 0 || (props.block.stderr?.length || 0) > 0
})

// Parsed stdout with ANSI colors
const parsedStdout = computed(() => {
  if (!props.block.stdout) return ''
  return parseAnsi(props.block.stdout)
})

// Parsed stderr with ANSI colors
const parsedStderr = computed(() => {
  if (!props.block.stderr) return ''
  return parseAnsi(props.block.stderr)
})

// Runtime display
const runtimeDisplay = computed(() => {
  const ms = props.block.runtimeMs
  if (!ms) return null
  if (ms < 1000) return `${ms}ms`
  return `${(ms / 1000).toFixed(2)}s`
})

// Copy output (strip ANSI codes for clipboard)
async function copyOutput() {
  const text = [
    stripAnsi(props.block.stdout || ''),
    stripAnsi(props.block.stderr || '')
  ].filter(Boolean).join('\n')
  try {
    await navigator.clipboard.writeText(text)
    copySuccess.value = true
    setTimeout(() => copySuccess.value = false, 2000)
  } catch (e) {
    console.error('Failed to copy:', e)
  }
}

// Toggle code visibility
function toggleCode() {
  showCode.value = !showCode.value
}
</script>

<template>
  <div class="code-output-block" :class="[status, { streaming: isStreaming }]">
    <!-- Header -->
    <div class="output-header">
      <div class="header-info">
        <span class="material-symbols-outlined status-icon" :class="{ spinning: status === 'running' }">
          {{ statusIcon }}
        </span>
        <span class="lang-label">{{ langInfo.label }}</span>
        <span class="status-label">
          {{ status === 'running' ? 'Running...' : status === 'success' ? 'Completed' : status === 'error' ? 'Failed' : 'Unknown' }}
        </span>
        <span v-if="runtimeDisplay" class="runtime">{{ runtimeDisplay }}</span>
        <span v-if="block.exitCode !== undefined && block.exitCode !== 0" class="exit-code">
          Exit: {{ block.exitCode }}
        </span>
      </div>

      <div class="header-actions">
        <button v-if="block.code" class="action-btn" :title="showCode ? 'Hide code' : 'Show code'" @click="toggleCode">
          <span class="material-symbols-outlined">{{ showCode ? 'visibility_off' : 'code' }}</span>
        </button>
        <button v-if="hasOutput" class="action-btn" title="Copy output" @click="copyOutput">
          <span class="material-symbols-outlined">{{ copySuccess ? 'check' : 'content_copy' }}</span>
        </button>
      </div>
    </div>

    <!-- Code (collapsible) -->
    <div v-if="showCode && block.code" class="code-section">
      <pre class="code-content"><code>{{ block.code }}</code></pre>
    </div>

    <!-- Output terminal -->
    <div class="terminal-output">
      <!-- Stdout -->
      <div v-if="block.stdout" class="output-stream stdout">
        <pre v-html="parsedStdout"></pre>
      </div>

      <!-- Stderr -->
      <div v-if="block.stderr" class="output-stream stderr">
        <pre v-html="parsedStderr"></pre>
      </div>

      <!-- No output -->
      <div v-if="!hasOutput && !isStreaming" class="no-output">
        <span class="material-symbols-outlined">info</span>
        <span>No output</span>
      </div>

      <!-- Streaming indicator -->
      <div v-if="isStreaming" class="streaming-cursor">▊</div>
    </div>

    <!-- Output files -->
    <div v-if="block.outputFiles?.length" class="output-files">
      <div class="files-header">
        <span class="material-symbols-outlined">folder</span>
        <span>Generated Files ({{ block.outputFiles.length }})</span>
      </div>
      <div class="files-list">
        <div v-for="file in block.outputFiles" :key="file" class="file-item">
          <span class="material-symbols-outlined">draft</span>
          <span class="file-name">{{ file }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.code-output-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  overflow: hidden;
}

.code-output-block.success {
  border-color: #27ae60;
}

.code-output-block.error {
  border-color: #e74c3c;
}

.code-output-block.running {
  border-color: var(--c-primary);
}

/* Header */
.output-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  background: var(--bg-panel);
  border-bottom: 1px solid var(--c-border);
}

.header-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.status-icon {
  font-size: 18px;
}

.code-output-block.success .status-icon { color: #27ae60; }
.code-output-block.error .status-icon { color: #e74c3c; }
.code-output-block.running .status-icon { color: var(--c-primary); }

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.lang-label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.status-label {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.runtime {
  font-size: 0.75rem;
  padding: 2px 8px;
  background: var(--bg-card);
  border-radius: 10px;
  color: var(--c-text-muted);
}

.exit-code {
  font-size: 0.75rem;
  padding: 2px 8px;
  background: #e74c3c20;
  border-radius: 10px;
  color: #e74c3c;
}

.header-actions {
  display: flex;
  gap: 4px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  background: transparent;
  border: none;
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s;
}

.action-btn:hover {
  background: var(--bg-card);
  color: var(--c-primary);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Code section */
.code-section {
  border-bottom: 1px solid var(--c-border);
  background: #1e1e1e;
}

.code-content {
  margin: 0;
  padding: 12px 14px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  color: #d4d4d4;
  overflow-x: auto;
}

/* Terminal output */
.terminal-output {
  padding: 12px 14px;
  background: #0d1117;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  min-height: 60px;
  max-height: 400px;
  overflow: auto;
}

.output-stream pre {
  margin: 0;
  white-space: pre-wrap;
  word-wrap: break-word;
}

.stdout pre {
  color: #c9d1d9;
}

.stderr pre {
  color: #f85149;
}

.no-output {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #6e7681;
  font-family: inherit;
}

.no-output .material-symbols-outlined {
  font-size: 18px;
}

.streaming-cursor {
  display: inline-block;
  color: #58a6ff;
  animation: blink 1s step-end infinite;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

/* Output files */
.output-files {
  border-top: 1px solid var(--c-border);
  padding: 10px 14px;
  background: var(--bg-panel);
}

.files-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
  margin-bottom: 8px;
}

.files-header .material-symbols-outlined {
  font-size: 18px;
}

.files-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.file-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  font-size: 0.8rem;
  color: var(--c-text-main);
}

.file-item .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-primary);
}

.file-name {
  max-width: 200px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ANSI Color Classes */
.terminal-output :deep(.ansi-bold) { font-weight: bold; }
.terminal-output :deep(.ansi-dim) { opacity: 0.7; }
.terminal-output :deep(.ansi-italic) { font-style: italic; }
.terminal-output :deep(.ansi-underline) { text-decoration: underline; }
.terminal-output :deep(.ansi-black) { color: #484f58; }
.terminal-output :deep(.ansi-red) { color: #f85149; }
.terminal-output :deep(.ansi-green) { color: #7ee787; }
.terminal-output :deep(.ansi-yellow) { color: #d29922; }
.terminal-output :deep(.ansi-blue) { color: #58a6ff; }
.terminal-output :deep(.ansi-magenta) { color: #bc8cff; }
.terminal-output :deep(.ansi-cyan) { color: #39c5cf; }
.terminal-output :deep(.ansi-white) { color: #c9d1d9; }
.terminal-output :deep(.ansi-bright-black) { color: #6e7681; }
.terminal-output :deep(.ansi-bright-red) { color: #ff7b72; }
.terminal-output :deep(.ansi-bright-green) { color: #aff5b4; }
.terminal-output :deep(.ansi-bright-yellow) { color: #e3b341; }
.terminal-output :deep(.ansi-bright-blue) { color: #79c0ff; }
.terminal-output :deep(.ansi-bright-magenta) { color: #d2a8ff; }
.terminal-output :deep(.ansi-bright-cyan) { color: #56d4dd; }
.terminal-output :deep(.ansi-bright-white) { color: #f0f6fc; }

/* Light theme */
[data-theme="light"] .terminal-output {
  background: #f6f8fa;
}
[data-theme="light"] .stdout pre { color: #24292f; }
[data-theme="light"] .stderr pre { color: #cf222e; }
[data-theme="light"] .code-section { background: #f6f8fa; }
[data-theme="light"] .code-content { color: #24292f; }

[data-theme="light"] .terminal-output :deep(.ansi-black) { color: #24292f; }
[data-theme="light"] .terminal-output :deep(.ansi-red) { color: #cf222e; }
[data-theme="light"] .terminal-output :deep(.ansi-green) { color: #1a7f37; }
[data-theme="light"] .terminal-output :deep(.ansi-yellow) { color: #9a6700; }
[data-theme="light"] .terminal-output :deep(.ansi-blue) { color: #0969da; }
[data-theme="light"] .terminal-output :deep(.ansi-magenta) { color: #8250df; }
[data-theme="light"] .terminal-output :deep(.ansi-cyan) { color: #1b7c83; }
[data-theme="light"] .terminal-output :deep(.ansi-white) { color: #6e7781; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-black) { color: #57606a; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-red) { color: #a40e26; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-green) { color: #116329; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-yellow) { color: #7d4e00; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-blue) { color: #0550ae; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-magenta) { color: #6639ba; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-cyan) { color: #136061; }
[data-theme="light"] .terminal-output :deep(.ansi-bright-white) { color: #24292f; }
</style>
