<script setup lang="ts">
/**
 * Web Search Block Component
 * Displays web search results with citations
 */
import type { WebSearchBlock } from '@/types/message'

defineProps<{
  block: WebSearchBlock
  isStreaming?: boolean
}>()
</script>

<template>
  <div class="web-search-block">
    <div class="search-header">
      <span class="material-symbols-outlined icon">travel_explore</span>
      <span class="query">搜索：{{ block.query }}</span>
      <span v-if="isStreaming && block.status === 'streaming'" class="searching">
        搜索中...
      </span>
    </div>

    <div v-if="block.results.length > 0" class="search-results">
      <a
        v-for="(result, i) in block.results"
        :key="i"
        :href="result.url"
        target="_blank"
        rel="noopener noreferrer"
        class="result-item"
      >
        <div class="result-index">[{{ i + 1 }}]</div>
        <div class="result-content">
          <div class="result-title">
            <img
              v-if="result.favicon"
              :src="result.favicon"
              class="favicon"
              @error="($event.target as HTMLImageElement).style.display = 'none'"
            />
            {{ result.title }}
          </div>
          <div class="result-snippet">{{ result.snippet }}</div>
          <div class="result-url">{{ result.url }}</div>
        </div>
      </a>
    </div>
  </div>
</template>

<style scoped>
.web-search-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid #3498db;
  margin: 0.75em 0;
  overflow: hidden;
}

.search-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-border);
}

.icon {
  font-size: 18px;
  color: #3498db;
}

.query {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.searching {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  animation: pulse 1.5s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 0.5; }
  50% { opacity: 1; }
}

.search-results {
  max-height: 300px;
  overflow-y: auto;
}

.result-item {
  display: flex;
  gap: 10px;
  padding: 10px 14px;
  text-decoration: none;
  color: inherit;
  border-bottom: 1px solid var(--c-border);
  transition: background 0.15s ease;
}

.result-item:last-child {
  border-bottom: none;
}

.result-item:hover {
  background: var(--bg-main);
}

.result-index {
  font-size: 0.75rem;
  color: #3498db;
  font-weight: 600;
  min-width: 24px;
  padding-top: 2px;
}

.result-content {
  flex: 1;
  min-width: 0;
}

.result-title {
  font-size: 0.85rem;
  font-weight: 500;
  color: #3498db;
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 3px;
}

.favicon {
  width: 14px;
  height: 14px;
  border-radius: 2px;
}

.result-snippet {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.result-url {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  opacity: 0.7;
}
</style>
