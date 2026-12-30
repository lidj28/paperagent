<script setup lang="ts">
/**
 * DocumentCard - PDF 文档卡片组件
 *
 * 用于显示 PDF 文件的信息，包括标题、文件名、页数、标签等。
 * 这是"文件管理"的一部分，管理 PDF 文档库。
 */
import type { SessionInfo } from '@/api/pdfChat'

// SessionInfo 实际上代表一个 PDF 文档（后端以 session 存储）
defineProps<{
  document: SessionInfo
  isActive?: boolean
  isPinned?: boolean
  isArchived?: boolean
  isRenaming?: boolean
  isDeleting?: boolean
  renameValue?: string
  tags?: string[]
  /** 所属文件夹名（时间视图下显示归属 chip） */
  folderName?: string
}>()

const emit = defineEmits<{
  click: []
  dblclick: []
  contextmenu: [event: MouseEvent]
  delete: []
  'update:renameValue': [value: string]
  finishRename: []
  cancelRename: []
  dragstart: [event: DragEvent]
  dragend: []
}>()

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diff = now.getTime() - date.getTime()
  if (diff < 60000) return '刚刚'
  if (diff < 3600000) return `${Math.floor(diff / 60000)}分钟前`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)}小时前`
  if (diff < 604800000) return `${Math.floor(diff / 86400000)}天前`
  return date.toLocaleDateString('zh-CN')
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter') emit('finishRename')
  if (e.key === 'Escape') emit('cancelRename')
}

function handleInput(e: Event) {
  const target = e.target as HTMLInputElement
  emit('update:renameValue', target.value)
}

function handleDelete(e: MouseEvent) {
  e.stopPropagation()
  emit('delete')
}

function handleDragStart(e: DragEvent) {
  // 重命名中不拖，否则输入框选词会被拖拽劫持
  emit('dragstart', e)
}
</script>

<template>
  <div
    class="document-card"
    :class="{ active: isActive, pinned: isPinned, archived: isArchived, deleting: isDeleting }"
    :draggable="!isRenaming"
    @click="emit('click')"
    @dblclick.stop="emit('dblclick')"
    @contextmenu="emit('contextmenu', $event)"
    @dragstart="handleDragStart"
    @dragend="emit('dragend')"
  >
    <!-- PDF 图标 -->
    <div class="card-icon">
      <span class="material-symbols-outlined">
        {{ isArchived ? 'archive' : 'picture_as_pdf' }}
      </span>
    </div>

    <!-- 内容区 -->
    <div class="card-content">
      <!-- 重命名输入框 -->
      <input
        v-if="isRenaming"
        type="text"
        class="rename-input"
        :value="renameValue"
        @input="handleInput"
        @blur="emit('finishRename')"
        @keydown="handleKeydown"
        @click.stop
      />
      <!-- 标题 -->
      <div v-else class="card-title" :title="document.title">{{ document.title }}</div>

      <!-- 元信息 -->
      <div class="card-meta">
        <span class="meta-item">
          <span class="material-symbols-outlined">description</span>
          {{ document.page_count }} 页
        </span>
        <span v-if="document.message_count > 0" class="meta-item">
          <span class="material-symbols-outlined">chat</span>
          {{ document.message_count }} 条对话
        </span>
        <span class="meta-item">
          <span class="material-symbols-outlined">schedule</span>
          {{ formatDate(document.created_at) }}
        </span>
      </div>

      <!-- 标签 / 所属文件夹 -->
      <div v-if="folderName || (tags && tags.length > 0)" class="card-tags">
        <span v-if="folderName" class="folder-chip" :title="`所属文件夹：${folderName}`">
          <span class="material-symbols-outlined">folder</span>
          {{ folderName }}
        </span>
        <span v-for="tag in (tags || []).slice(0, 3)" :key="tag" class="tag-chip">{{ tag }}</span>
        <span v-if="tags && tags.length > 3" class="tag-more">+{{ tags.length - 3 }}</span>
      </div>
    </div>

    <!-- 右侧操作区 -->
    <div class="card-actions">
      <div v-if="isPinned" class="pin-indicator" title="已置顶">
        <span class="material-symbols-outlined">push_pin</span>
      </div>
      <button
        class="delete-btn"
        title="删除"
        @click="handleDelete"
      >
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.document-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
  margin-bottom: 4px;
  position: relative;
}

.document-card:hover {
  background: rgba(255, 255, 255, 0.05);
}

.document-card.active {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
}

.document-card.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 8px;
  bottom: 8px;
  width: 3px;
  background: var(--c-primary, #00f2ff);
  border-radius: 0 3px 3px 0;
}

.document-card.deleting {
  opacity: 0.5;
  pointer-events: none;
}

/* PDF 图标 */
.card-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 62, 62, 0.1);
  border-radius: 8px;
  flex-shrink: 0;
}

.card-icon .material-symbols-outlined {
  font-size: 20px;
  color: #ff6b6b;
}

/* 内容区 */
.card-content {
  flex: 1;
  min-width: 0;
}

.card-title {
  font-size: 0.85rem;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--c-text-main, #e6e6e6);
}

.rename-input {
  width: 100%;
  padding: 4px 8px;
  background: var(--bg-main, #0a0e14);
  border: 1px solid var(--c-primary, #00f2ff);
  border-radius: 4px;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.85rem;
  outline: none;
}

/* 元信息 */
.card-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: 0.7rem;
  color: var(--c-text-muted, #6b7280);
}

.meta-item .material-symbols-outlined {
  font-size: 12px;
}

/* 右侧操作区 */
.card-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
  padding-top: 2px;
}

.pin-indicator {
  color: var(--c-primary, #00f2ff);
}

.pin-indicator .material-symbols-outlined {
  font-size: 14px;
}

.delete-btn {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 4px;
  opacity: 0;
  transition: all 0.12s ease;
}

.document-card:hover .delete-btn {
  opacity: 1;
}

.delete-btn:hover {
  background: rgba(255, 62, 62, 0.15);
  color: var(--c-alert, #ff3e3e);
}

.delete-btn .material-symbols-outlined {
  font-size: 16px;
}

/* 标签 */
.card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 6px;
}

.tag-chip {
  padding: 2px 8px;
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  border-radius: 10px;
  font-size: 0.65rem;
  color: var(--c-primary, #00f2ff);
}

.tag-more {
  padding: 2px 6px;
  font-size: 0.65rem;
  color: var(--c-text-muted, #6b7280);
}

/* 所属文件夹 */
.folder-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 8px;
  background: rgba(255, 255, 255, 0.06);
  border-radius: 10px;
  font-size: 0.65rem;
  color: var(--c-text-muted, #6b7280);
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.folder-chip .material-symbols-outlined {
  font-size: 11px;
}

/* 归档状态 */
.document-card.archived {
  opacity: 0.6;
}

.document-card.archived .card-icon {
  background: rgba(255, 179, 71, 0.1);
}

.document-card.archived .card-icon .material-symbols-outlined {
  color: var(--c-warning, #ffb347);
}
</style>
