<script setup lang="ts">
/**
 * Knowledge Base List Component
 * Sidebar list of knowledge bases with actions
 */
import type { KnowledgeBase } from '@/types/knowledge'

defineProps<{
  bases: KnowledgeBase[]
  selectedId: string | null
}>()

const emit = defineEmits<{
  select: [baseId: string]
  delete: [baseId: string]
  create: []
}>()

// Format date
function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  return date.toLocaleDateString('zh-CN', {
    month: 'short',
    day: 'numeric',
  })
}

// Get status icon
function getStatusIcon(base: KnowledgeBase): string {
  const hasProcessing = base.items?.some(i => i.status === 'processing')
  const hasFailed = base.items?.some(i => i.status === 'failed')
  if (hasProcessing) return 'sync'
  if (hasFailed) return 'error'
  return 'check_circle'
}

// Get status class
function getStatusClass(base: KnowledgeBase): string {
  const hasProcessing = base.items?.some(i => i.status === 'processing')
  const hasFailed = base.items?.some(i => i.status === 'failed')
  if (hasProcessing) return 'processing'
  if (hasFailed) return 'error'
  return 'success'
}
</script>

<template>
  <div class="knowledge-list">
    <!-- Search -->
    <div class="list-header">
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input type="text" placeholder="搜索知识库..." />
      </div>
    </div>

    <!-- List -->
    <div class="list-content">
      <div
        v-for="base in bases"
        :key="base.id"
        class="base-item"
        :class="{ selected: selectedId === base.id }"
        @click="emit('select', base.id)"
      >
        <div class="base-icon">
          <span class="material-symbols-outlined">folder</span>
        </div>
        <div class="base-info">
          <div class="base-name">{{ base.name }}</div>
          <div class="base-meta">
            <span class="doc-count">{{ base.documentCount }} 文档</span>
            <span class="separator">·</span>
            <span class="date">{{ formatDate(base.updatedAt) }}</span>
          </div>
        </div>
        <div class="base-status" :class="getStatusClass(base)">
          <span class="material-symbols-outlined" :class="{ spinning: getStatusIcon(base) === 'sync' }">
            {{ getStatusIcon(base) }}
          </span>
        </div>
        <button
          class="delete-btn"
          title="删除"
          @click.stop="emit('delete', base.id)"
        >
          <span class="material-symbols-outlined">delete</span>
        </button>
      </div>

      <!-- Empty state -->
      <div v-if="bases.length === 0" class="empty-list">
        <span class="material-symbols-outlined">folder_off</span>
        <p>暂无知识库</p>
        <button class="create-link" @click="emit('create')">
          创建第一个知识库
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.knowledge-list {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.list-header {
  padding: 12px;
  border-bottom: 1px solid var(--c-border);
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-box input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.search-box input::placeholder {
  color: var(--c-text-muted);
}

.list-content {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.base-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s ease;
  position: relative;
}

.base-item:hover {
  background: var(--bg-main);
}

.base-item.selected {
  background: var(--c-primary-dim);
  border-left: 3px solid var(--c-primary);
}

.base-icon {
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 8px;
  flex-shrink: 0;
}

.base-icon .material-symbols-outlined {
  font-size: 22px;
  color: var(--c-primary);
}

.base-info {
  flex: 1;
  min-width: 0;
}

.base-name {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.base-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-top: 4px;
}

.separator {
  opacity: 0.5;
}

.base-status {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.base-status .material-symbols-outlined {
  font-size: 16px;
}

.base-status.success {
  color: var(--c-success, #10b981);
}

.base-status.processing {
  color: var(--c-primary);
}

.base-status.error {
  color: var(--c-alert);
}

.delete-btn {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  opacity: 0;
  transition: all 0.2s ease;
}

.base-item:hover .delete-btn {
  opacity: 1;
}

.delete-btn:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.delete-btn .material-symbols-outlined {
  font-size: 18px;
}

.empty-list {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  text-align: center;
  color: var(--c-text-muted);
}

.empty-list .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.3;
  margin-bottom: 12px;
}

.empty-list p {
  font-size: 0.9rem;
  margin: 0 0 16px 0;
}

.create-link {
  background: transparent;
  border: 1px solid var(--c-primary);
  color: var(--c-primary);
  padding: 8px 16px;
  border-radius: 6px;
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.create-link:hover {
  background: var(--c-primary-dim);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
