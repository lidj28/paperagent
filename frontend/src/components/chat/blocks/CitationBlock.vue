<script setup lang="ts">
/**
 * Citation Block Component
 * Displays references and citations from web search or knowledge base
 */
import type { CitationBlock, Citation } from '@/types/message'

const props = defineProps<{
  block: CitationBlock
  isStreaming?: boolean
}>()

// Get icon for citation source
function getSourceIcon(source: Citation['source']): string {
  switch (source) {
    case 'web_search':
      return 'language'
    case 'knowledge_base':
      return 'folder'
    case 'document':
      return 'description'
    default:
      return 'link'
  }
}

// Get source label
function getSourceLabel(source: Citation['source']): string {
  switch (source) {
    case 'web_search':
      return '网页'
    case 'knowledge_base':
      return '知识库'
    case 'document':
      return '文档'
    default:
      return '引用'
  }
}

// Open URL in new tab
function openUrl(url?: string) {
  if (url) {
    window.open(url, '_blank', 'noopener,noreferrer')
  }
}
</script>

<template>
  <div class="citation-block">
    <div class="citation-header">
      <span class="material-symbols-outlined icon">format_quote</span>
      <span class="title">引用来源</span>
      <span class="count">{{ block.citations.length }} 条</span>
    </div>
    <div class="citation-list">
      <div
        v-for="citation in block.citations"
        :key="citation.id"
        class="citation-item"
        :class="{ clickable: !!citation.url }"
        @click="openUrl(citation.url)"
      >
        <div class="citation-number">{{ citation.number }}</div>
        <div class="citation-content">
          <div class="citation-title">
            <span class="material-symbols-outlined source-icon">
              {{ getSourceIcon(citation.source) }}
            </span>
            {{ citation.title }}
          </div>
          <div v-if="citation.snippet" class="citation-snippet">
            {{ citation.snippet }}
          </div>
          <div class="citation-meta">
            <span class="source-badge">{{ getSourceLabel(citation.source) }}</span>
            <span v-if="citation.url" class="citation-url">{{ citation.url }}</span>
          </div>
        </div>
        <div v-if="citation.favicon" class="citation-favicon">
          <img :src="citation.favicon" :alt="citation.title" />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.citation-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  margin: 0.75em 0;
  overflow: hidden;
}

.citation-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-border);
}

.icon {
  font-size: 18px;
  color: var(--c-primary);
}

.title {
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.count {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  padding: 2px 6px;
  background: var(--bg-main);
  border-radius: 3px;
}

.citation-list {
  max-height: 400px;
  overflow-y: auto;
}

.citation-item {
  display: flex;
  gap: 12px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--c-border);
  transition: background 0.2s ease;
}

.citation-item:last-child {
  border-bottom: none;
}

.citation-item.clickable {
  cursor: pointer;
}

.citation-item.clickable:hover {
  background: var(--bg-main);
}

.citation-number {
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary);
  color: var(--bg-main);
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 4px;
}

.citation-content {
  flex: 1;
  min-width: 0;
}

.citation-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 4px;
}

.source-icon {
  font-size: 16px;
  color: var(--c-text-muted);
}

.citation-snippet {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.4;
  margin-bottom: 6px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.citation-meta {
  display: flex;
  align-items: center;
  gap: 8px;
}

.source-badge {
  font-size: 0.7rem;
  padding: 2px 6px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.citation-url {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.citation-favicon {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
}

.citation-favicon img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
</style>
