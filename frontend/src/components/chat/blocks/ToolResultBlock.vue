<script setup lang="ts">
/**
 * Tool Result Block Component
 * Displays the result of a tool execution with expand/collapse and JSON tree support
 */
import { computed, ref } from 'vue'
import type { ToolResultBlock } from '@/types/message'
import JsonTreeViewer from './JsonTreeViewer.vue'
import KnowledgeCitation from '../KnowledgeCitation.vue'
import type { KnowledgeResult } from '../KnowledgeCitation.vue'

const props = defineProps<{
  block: ToolResultBlock
  isStreaming?: boolean
  /** Max characters before auto-collapse (default: 500) */
  maxChars?: number
}>()

const MAX_CHARS = props.maxChars ?? 500
const expanded = ref(false)
const viewMode = ref<'text' | 'tree'>('text')

// Check if content is structured JSON (object/array)
const isJsonObject = computed(() => {
  const c = props.block.content
  if (typeof c === 'object' && c !== null) return true
  if (typeof c === 'string') {
    const trimmed = c.trim()
    if ((trimmed.startsWith('{') && trimmed.endsWith('}')) ||
        (trimmed.startsWith('[') && trimmed.endsWith(']'))) {
      try { JSON.parse(trimmed); return true } catch { return false }
    }
  }
  return false
})

// Parsed JSON for tree viewer
const jsonData = computed(() => {
  const c = props.block.content
  if (typeof c === 'object' && c !== null) return c
  if (typeof c === 'string') {
    try { return JSON.parse(c.trim()) } catch { return null }
  }
  return null
})

// Auto-select tree view for JSON objects
if (isJsonObject.value) {
  viewMode.value = 'tree'
}

// Detect knowledge_search tool results and parse citations
const isKnowledgeSearch = computed(() => {
  return props.block.toolName === 'knowledge_search'
})

const knowledgeResults = computed<KnowledgeResult[]>(() => {
  if (!isKnowledgeSearch.value) return []
  const raw = typeof props.block.content === 'string'
    ? props.block.content
    : JSON.stringify(props.block.content)

  // Try JSON array first
  try {
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) {
      return parsed.map((item: any, i: number) => ({
        index: i + 1,
        source: item.source || item.title || item.filename || '未知来源',
        content: item.content || item.text || '',
        score: item.score ?? item.relevance_score,
        page: item.page ?? item.page_number,
        kb_name: item.kb_name ?? item.knowledge_base,
      }))
    }
  } catch { /* not JSON */ }

  // Parse text format: [1] Source: xxx (KB: yyy)\nScore: 0.xxx\ncontent...
  const results: KnowledgeResult[] = []
  const blocks = raw.split(/(?=\[\d+\])/).filter(Boolean)
  for (const block of blocks) {
    const indexMatch = block.match(/^\[(\d+)\]/)
    if (!indexMatch) continue
    const idx = parseInt(indexMatch[1])
    const sourceMatch = block.match(/Source:\s*(.+?)(?:\s*\(KB:\s*(.+?)\))?$/m)
    const scoreMatch = block.match(/Score:\s*([\d.]+)/)
    const pageMatch = block.match(/Page:\s*(\d+)/)
    const contentLines = block.split('\n').filter(l =>
      !l.match(/^\[\d+\]/) && !l.match(/^Source:/) && !l.match(/^Score:/) && !l.match(/^Page:/)
    ).join('\n').trim()

    results.push({
      index: idx,
      source: sourceMatch?.[1]?.trim() || '未知来源',
      content: contentLines,
      score: scoreMatch ? parseFloat(scoreMatch[1]) : undefined,
      page: pageMatch ? parseInt(pageMatch[1]) : undefined,
      kb_name: sourceMatch?.[2]?.trim(),
    })
  }
  return results
})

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

// Check if content is long enough to collapse
const isLong = computed(() => formattedContent.value.length > MAX_CHARS)

// Content to display (truncated or full)
const displayContent = computed(() => {
  if (!isLong.value || expanded.value) {
    return formattedContent.value
  }
  return formattedContent.value.slice(0, MAX_CHARS) + '...'
})

// Line count for display
const lineCount = computed(() => formattedContent.value.split('\n').length)

function toggleExpand() {
  expanded.value = !expanded.value
}
</script>

<template>
  <!-- Knowledge search: render as citation card -->
  <KnowledgeCitation
    v-if="isKnowledgeSearch && knowledgeResults.length > 0"
    :results="knowledgeResults"
  />
  <div v-else class="tool-result-block" :class="{ error: block.isError, collapsed: isLong && !expanded && viewMode === 'text' }">
    <div class="result-header">
      <div class="result-info">
        <span class="material-symbols-outlined icon">
          {{ block.isError ? 'error' : 'check_circle' }}
        </span>
        <span class="tool-name">{{ block.toolName }}</span>
        <span class="result-label">{{ block.isError ? '执行失败' : '执行结果' }}</span>
      </div>
      <div class="header-actions">
        <!-- View mode toggle for JSON -->
        <div v-if="isJsonObject" class="view-toggle">
          <button
            class="toggle-btn"
            :class="{ active: viewMode === 'tree' }"
            @click="viewMode = 'tree'"
            title="Tree View"
          >
            <span class="material-symbols-outlined">account_tree</span>
          </button>
          <button
            class="toggle-btn"
            :class="{ active: viewMode === 'text' }"
            @click="viewMode = 'text'"
            title="Text View"
          >
            <span class="material-symbols-outlined">code</span>
          </button>
        </div>
        <!-- Expand/Collapse button -->
        <button v-if="isLong && viewMode === 'text'" class="expand-btn" @click="toggleExpand">
          <span class="material-symbols-outlined">
            {{ expanded ? 'expand_less' : 'expand_more' }}
          </span>
          <span>{{ expanded ? 'Collapse' : `Expand (${lineCount} lines)` }}</span>
        </button>
      </div>
    </div>
    <div class="result-content">
      <!-- JSON Tree View -->
      <JsonTreeViewer
        v-if="viewMode === 'tree' && jsonData !== null"
        :data="jsonData"
        :expand-depth="2"
        :label="block.toolName"
      />
      <!-- Text View -->
      <pre v-else>{{ displayContent }}</pre>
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

.header-actions {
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

/* View toggle */
.view-toggle {
  display: flex;
  gap: 2px;
  padding: 2px;
  background: var(--bg-main);
  border-radius: 6px;
}

.toggle-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 24px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.toggle-btn:hover {
  color: var(--c-text-main);
}

.toggle-btn.active {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.toggle-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Expand button */
.expand-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: transparent;
  border: var(--border-base);
  border-radius: 12px;
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.expand-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary-dim);
  background: var(--c-primary-dim);
}

.expand-btn .material-symbols-outlined {
  font-size: 16px;
}
</style>
