<script setup lang="ts">
/**
 * Web Search Block Component
 * Displays web search results with citations
 * Enhanced with collapsible results and better status display
 */
import { ref, computed } from 'vue'
import type { WebSearchBlock } from '@/types/message'

const props = defineProps<{
  block: WebSearchBlock
  isStreaming?: boolean
}>()

const collapsed = ref(false)

// Status text
const statusText = computed(() => {
  if (props.isStreaming && props.block.status === 'streaming') {
    return '搜索中...'
  }
  if (props.block.results.length > 0) {
    return `找到 ${props.block.results.length} 个结果`
  }
  return '无结果'
})

// Extract domain from URL
function getDomain(url: string): string {
  try {
    const urlObj = new URL(url)
    return urlObj.hostname.replace('www.', '')
  } catch {
    return url
  }
}

// Get favicon URL
function getFaviconUrl(url: string): string {
  try {
    const urlObj = new URL(url)
    return `https://www.google.com/s2/favicons?domain=${urlObj.hostname}&sz=32`
  } catch {
    return ''
  }
}
</script>

<template>
  <div class="web-search-block" :class="{ collapsed, streaming: isStreaming && block.status === 'streaming' }">
    <div class="search-header" @click="collapsed = !collapsed">
      <div class="header-left">
        <div class="icon-wrapper" :class="{ searching: isStreaming && block.status === 'streaming' }">
          <span class="material-symbols-outlined icon">travel_explore</span>
          <div v-if="isStreaming && block.status === 'streaming'" class="search-rings">
            <div class="ring"></div>
            <div class="ring"></div>
          </div>
        </div>
        <div class="header-info">
          <span class="query">{{ block.query }}</span>
          <span class="status" :class="{ active: isStreaming && block.status === 'streaming' }">
            {{ statusText }}
          </span>
        </div>
      </div>
      <button class="toggle-btn">
        <span class="material-symbols-outlined">
          {{ collapsed ? 'expand_more' : 'expand_less' }}
        </span>
      </button>
    </div>

    <div v-if="!collapsed && block.results.length > 0" class="search-results">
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
              :src="result.favicon || getFaviconUrl(result.url)"
              class="favicon"
              @error="($event.target as HTMLImageElement).style.display = 'none'"
            />
            {{ result.title }}
          </div>
          <div class="result-snippet">{{ result.snippet }}</div>
          <div class="result-meta">
            <span class="domain">{{ getDomain(result.url) }}</span>
            <span class="material-symbols-outlined link-icon">open_in_new</span>
          </div>
        </div>
      </a>
    </div>

    <!-- Empty state when no results -->
    <div v-if="!collapsed && block.results.length === 0 && block.status !== 'streaming'" class="empty-results">
      <span class="material-symbols-outlined">search_off</span>
      <span>未找到相关结果</span>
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
  border-radius: 0 8px 8px 0;
  transition: all 0.3s ease;
}

.web-search-block.streaming {
  border-left-color: #00b4d8;
  box-shadow: 0 0 20px rgba(0, 180, 216, 0.1);
}

.search-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 14px;
  cursor: pointer;
  transition: background 0.2s ease;
}

.search-header:hover {
  background: var(--bg-main);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.icon-wrapper {
  position: relative;
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.icon {
  font-size: 22px;
  color: #3498db;
  z-index: 1;
}

.icon-wrapper.searching .icon {
  color: #00b4d8;
  animation: iconPulse 1.5s ease-in-out infinite;
}

@keyframes iconPulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.1); }
}

.search-rings {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}

.ring {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 28px;
  height: 28px;
  border: 2px solid #00b4d8;
  border-radius: 50%;
  opacity: 0;
  animation: ringExpand 1.5s ease-out infinite;
}

.ring:nth-child(2) {
  animation-delay: 0.5s;
}

@keyframes ringExpand {
  0% {
    transform: translate(-50%, -50%) scale(0.8);
    opacity: 0.6;
  }
  100% {
    transform: translate(-50%, -50%) scale(2);
    opacity: 0;
  }
}

.header-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.query {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.status {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.status.active {
  color: #00b4d8;
}

.toggle-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  display: flex;
  align-items: center;
  border-radius: 4px;
  transition: all 0.2s ease;
}

.toggle-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.search-results {
  max-height: 350px;
  overflow-y: auto;
  border-top: 1px solid var(--c-border);
}

.result-item {
  display: flex;
  gap: 12px;
  padding: 12px 14px;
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

.result-item:hover .link-icon {
  opacity: 1;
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
  font-size: 0.9rem;
  font-weight: 500;
  color: #3498db;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.favicon {
  width: 16px;
  height: 16px;
  border-radius: 3px;
  flex-shrink: 0;
}

.result-snippet {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin-bottom: 6px;
}

.result-meta {
  display: flex;
  align-items: center;
  gap: 6px;
}

.domain {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  opacity: 0.8;
}

.link-icon {
  font-size: 14px;
  color: var(--c-text-muted);
  opacity: 0;
  transition: opacity 0.2s ease;
}

.empty-results {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 24px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  border-top: 1px solid var(--c-border);
}

.empty-results .material-symbols-outlined {
  font-size: 20px;
  opacity: 0.5;
}

/* Scrollbar styling */
.search-results::-webkit-scrollbar {
  width: 6px;
}

.search-results::-webkit-scrollbar-track {
  background: transparent;
}

.search-results::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 3px;
}

.search-results::-webkit-scrollbar-thumb:hover {
  background: var(--c-text-muted);
}
</style>
