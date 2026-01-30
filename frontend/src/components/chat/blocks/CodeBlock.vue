<script setup lang="ts">
/**
 * Code Block Component
 * Syntax highlighted code with copy and actions
 */
import { computed, ref } from 'vue'
import hljs from 'highlight.js'
import type { CodeBlock } from '@/types/message'

const props = defineProps<{
  block: CodeBlock
  isStreaming?: boolean
}>()

const copied = ref(false)
const expanded = ref(true)

// Detect language or use provided
const language = computed(() => {
  if (props.block.language) return props.block.language
  // Try to detect from content
  const result = hljs.highlightAuto(props.block.content)
  return result.language || 'plaintext'
})

// Syntax highlighted HTML
const highlightedCode = computed(() => {
  try {
    if (language.value && hljs.getLanguage(language.value)) {
      return hljs.highlight(props.block.content, { language: language.value }).value
    }
    return hljs.highlightAuto(props.block.content).value
  } catch {
    return escapeHtml(props.block.content)
  }
})

// Line count for display
const lineCount = computed(() => {
  return props.block.content.split('\n').length
})

// Copy to clipboard
async function copyCode() {
  try {
    await navigator.clipboard.writeText(props.block.content)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Escape HTML for safe display
function escapeHtml(text: string): string {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

// Check if code is executable (HTML preview)
const isExecutable = computed(() => {
  return ['html', 'htm', 'svg'].includes(language.value.toLowerCase())
})

const showPreview = ref(false)
</script>

<template>
  <div class="code-block" :class="{ collapsed: !expanded }">
    <!-- Header -->
    <div class="code-header">
      <div class="code-info">
        <span class="language-badge">{{ language }}</span>
        <span v-if="block.filename" class="filename">{{ block.filename }}</span>
        <span class="line-count">{{ lineCount }} lines</span>
      </div>
      <div class="code-actions">
        <button
          v-if="isExecutable"
          class="action-btn"
          :class="{ active: showPreview }"
          @click="showPreview = !showPreview"
          title="Preview"
        >
          <span class="material-symbols-outlined">{{ showPreview ? 'code' : 'preview' }}</span>
        </button>
        <button
          class="action-btn"
          @click="expanded = !expanded"
          :title="expanded ? 'Collapse' : 'Expand'"
        >
          <span class="material-symbols-outlined">{{ expanded ? 'expand_less' : 'expand_more' }}</span>
        </button>
        <button
          class="action-btn"
          @click="copyCode"
          :title="copied ? 'Copied!' : 'Copy'"
        >
          <span class="material-symbols-outlined">{{ copied ? 'check' : 'content_copy' }}</span>
        </button>
      </div>
    </div>

    <!-- Code Content -->
    <div v-show="expanded && !showPreview" class="code-content">
      <pre><code v-html="highlightedCode"></code></pre>
    </div>

    <!-- HTML Preview -->
    <div v-if="expanded && showPreview && isExecutable" class="code-preview">
      <iframe
        :srcdoc="block.content"
        sandbox="allow-scripts"
        class="preview-frame"
      />
    </div>
  </div>
</template>

<style scoped>
.code-block {
  background: var(--bg-main);
  border: var(--border-base);
  margin: 0.75em 0;
  overflow: hidden;
}

.code-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: var(--bg-card);
  border-bottom: var(--border-base);
}

.code-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.language-badge {
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.filename {
  font-size: 0.8rem;
  color: var(--c-text-main);
  font-family: 'Fira Code', monospace;
}

.line-count {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.code-actions {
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
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.action-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn.active {
  color: var(--c-primary);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

.code-content {
  overflow-x: auto;
  max-height: 500px;
}

.code-content pre {
  margin: 0;
  padding: 12px 16px;
  font-family: 'Fira Code', 'Consolas', 'Monaco', monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  tab-size: 2;
}

.code-content code {
  font-family: inherit;
}

/* Collapsed state */
.code-block.collapsed .code-content {
  display: none;
}

/* Preview frame */
.code-preview {
  padding: 12px;
  background: #fff;
}

.preview-frame {
  width: 100%;
  min-height: 200px;
  border: 1px solid #ddd;
  background: #fff;
}

/* Highlight.js theme overrides */
.code-content :deep(.hljs-keyword) { color: #c678dd; }
.code-content :deep(.hljs-string) { color: #98c379; }
.code-content :deep(.hljs-number) { color: #d19a66; }
.code-content :deep(.hljs-comment) { color: #5c6370; font-style: italic; }
.code-content :deep(.hljs-function) { color: #61afef; }
.code-content :deep(.hljs-class) { color: #e5c07b; }
.code-content :deep(.hljs-variable) { color: #e06c75; }
.code-content :deep(.hljs-attr) { color: #d19a66; }
.code-content :deep(.hljs-tag) { color: #e06c75; }
.code-content :deep(.hljs-name) { color: #e06c75; }
.code-content :deep(.hljs-attribute) { color: #d19a66; }
.code-content :deep(.hljs-selector-class) { color: #d19a66; }
.code-content :deep(.hljs-selector-id) { color: #61afef; }
.code-content :deep(.hljs-built_in) { color: #e5c07b; }
.code-content :deep(.hljs-type) { color: #e5c07b; }
.code-content :deep(.hljs-params) { color: #abb2bf; }
.code-content :deep(.hljs-literal) { color: #56b6c2; }
.code-content :deep(.hljs-meta) { color: #61afef; }
</style>
