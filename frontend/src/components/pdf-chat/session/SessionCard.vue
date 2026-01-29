<script setup lang="ts">
/**
 * SessionCard - 会话卡片组件
 */
import type { SessionInfo } from '@/api/pdfChat'

defineProps<{
  session: SessionInfo
  isActive?: boolean
  isPinned?: boolean
  isRenaming?: boolean
  isDeleting?: boolean
  renameValue?: string
}>()

const emit = defineEmits<{
  (e: 'click'): void
  (e: 'contextmenu', event: MouseEvent): void
  (e: 'update:renameValue', value: string): void
  (e: 'finishRename'): void
  (e: 'cancelRename'): void
}>()

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diff = now.getTime() - date.getTime()
  if (diff < 60000) return 'Just now'
  if (diff < 3600000) return `${Math.floor(diff / 60000)}m`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)}h`
  if (diff < 604800000) return `${Math.floor(diff / 86400000)}d`
  return date.toLocaleDateString()
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter') emit('finishRename')
  if (e.key === 'Escape') emit('cancelRename')
}

function handleInput(e: Event) {
  const target = e.target as HTMLInputElement
  emit('update:renameValue', target.value)
}
</script>

<template>
  <div
    class="session-card"
    :class="{ active: isActive, pinned: isPinned, deleting: isDeleting }"
    @click="emit('click')"
    @contextmenu="emit('contextmenu', $event)"
  >
    <div class="card-icon">
      <span class="material-symbols-outlined">description</span>
    </div>
    <div class="card-content">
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
      <div v-else class="card-title">{{ session.title }}</div>
      <div class="card-meta">
        <span>{{ session.page_count }}p</span>
        <span class="dot">·</span>
        <span>{{ session.message_count }}msg</span>
        <span class="dot">·</span>
        <span>{{ formatDate(session.created_at) }}</span>
      </div>
    </div>
    <div v-if="isPinned" class="pin-indicator">
      <span class="material-symbols-outlined">push_pin</span>
    </div>
  </div>
</template>

<style scoped>
.session-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.12s ease;
  margin-bottom: 2px;
  position: relative;
}

.session-card:hover {
  background: rgba(255, 255, 255, 0.05);
}

.session-card.active {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
}

.session-card.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 8px;
  bottom: 8px;
  width: 2px;
  background: var(--c-primary, #00f2ff);
  border-radius: 0 2px 2px 0;
}

.session-card.deleting {
  opacity: 0.5;
  pointer-events: none;
}

.card-icon {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-main, #0a0e14);
  border-radius: 6px;
  flex-shrink: 0;
}

.card-icon .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary, #00f2ff);
}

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
}

.rename-input {
  width: 100%;
  padding: 2px 6px;
  background: var(--bg-main, #0a0e14);
  border: 1px solid var(--c-primary, #00f2ff);
  border-radius: 4px;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.85rem;
  outline: none;
}

.card-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.7rem;
  color: var(--c-text-muted, #6b7280);
  margin-top: 2px;
}

.card-meta .dot {
  opacity: 0.5;
}

.pin-indicator {
  color: var(--c-text-muted, #6b7280);
}

.pin-indicator .material-symbols-outlined {
  font-size: 14px;
}
</style>
