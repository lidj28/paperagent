<script setup lang="ts">
/**
 * Knowledge Citation Component
 * Renders knowledge base search results as a collapsible card
 * with numbered citations, source info, and relevance scores.
 */
import { ref } from 'vue'

export interface KnowledgeResult {
  index: number
  source: string
  content: string
  score?: number
  page?: number | string
  kb_name?: string
  metadata?: {
    page?: number
    page_end?: number
    section_path?: string[]
    chunk_index?: number
  }
}

defineProps<{
  results: KnowledgeResult[]
}>()

const expanded = ref(false)

function toggle() {
  expanded.value = !expanded.value
}

// Score color based on relevance
function scoreColor(score?: number): string {
  if (!score) return 'var(--c-text-muted)'
  if (score >= 0.8) return '#27ae60'
  if (score >= 0.5) return '#f39c12'
  return '#e74c3c'
}

// Truncate content for display
function truncate(text: string, max = 150): string {
  if (text.length <= max) return text
  return text.slice(0, max) + '…'
}
</script>

<template>
  <div class="knowledge-citation">
    <div class="kc-header" @click="toggle">
      <div class="kc-title">
        <span class="kc-icon">📚</span>
        <span>知识库引用</span>
        <span class="kc-count">{{ results.length }} 条</span>
      </div>
      <span class="material-symbols-outlined kc-chevron" :class="{ expanded }">
        expand_more
      </span>
    </div>
    <Transition name="kc-slide">
      <div v-if="expanded" class="kc-body">
        <div
          v-for="item in results"
          :key="item.index"
          class="kc-item"
        >
          <div class="kc-item-header">
            <span class="kc-number">[{{ item.index }}]</span>
            <span class="kc-source" :title="item.source">{{ item.source }}</span>
            <span v-if="item.metadata?.page || item.page" class="kc-page">p.{{ item.metadata?.page || item.page }}<span v-if="item.metadata?.page_end && item.metadata.page_end !== item.metadata.page">-{{ item.metadata.page_end }}</span></span>
            <span
              v-if="item.score != null"
              class="kc-score"
              :style="{ color: scoreColor(item.score) }"
            >
              {{ (item.score * 100).toFixed(0) }}%
            </span>
          </div>
          <div v-if="item.metadata?.section_path?.length" class="kc-section">
            <span class="material-symbols-outlined">account_tree</span>
            {{ item.metadata.section_path.join(' › ') }}
          </div>
          <div v-if="item.kb_name" class="kc-kb">
            <span class="material-symbols-outlined">folder</span>
            {{ item.kb_name }}
          </div>
          <div class="kc-content">{{ truncate(item.content) }}</div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.knowledge-citation {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid #8e44ad;
  border-radius: 8px;
  margin: 0.75em 0;
  overflow: hidden;
}

.kc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  cursor: pointer;
  user-select: none;
  transition: background 0.15s ease;
}

.kc-header:hover {
  background: var(--bg-main);
}

.kc-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.kc-icon {
  font-size: 1rem;
}

.kc-count {
  font-size: 0.7rem;
  padding: 2px 6px;
  background: rgba(142, 68, 173, 0.12);
  color: #8e44ad;
  border-radius: 4px;
}

.kc-chevron {
  font-size: 20px;
  color: var(--c-text-muted);
  transition: transform 0.2s ease;
}

.kc-chevron.expanded {
  transform: rotate(180deg);
}

.kc-body {
  border-top: 1px solid var(--c-border);
  max-height: 400px;
  overflow-y: auto;
}

.kc-item {
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-border);
}

.kc-item:last-child {
  border-bottom: none;
}

.kc-item-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.kc-number {
  flex-shrink: 0;
  font-size: 0.8rem;
  font-weight: 700;
  color: #8e44ad;
}

.kc-source {
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--c-text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.kc-page {
  flex-shrink: 0;
  font-size: 0.7rem;
  padding: 1px 5px;
  background: var(--bg-main);
  border-radius: 3px;
  color: var(--c-text-muted);
}

.kc-score {
  flex-shrink: 0;
  font-size: 0.7rem;
  font-weight: 600;
}

.kc-kb {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-bottom: 4px;
}

.kc-section {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.7rem;
  color: #8b5cf6;
  margin-bottom: 4px;
}

.kc-section .material-symbols-outlined {
  font-size: 13px;
}

.kc-kb .material-symbols-outlined {
  font-size: 14px;
}

.kc-content {
  font-size: 0.78rem;
  line-height: 1.5;
  color: var(--c-text-muted);
}

/* Slide transition */
.kc-slide-enter-active,
.kc-slide-leave-active {
  transition: max-height 0.25s ease, opacity 0.2s ease;
  overflow: hidden;
}

.kc-slide-enter-from,
.kc-slide-leave-to {
  max-height: 0;
  opacity: 0;
}

.kc-slide-enter-to,
.kc-slide-leave-from {
  max-height: 400px;
  opacity: 1;
}
</style>
