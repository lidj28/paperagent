<script setup lang="ts">
import { ref } from 'vue'
import { deleteSession, renameSession, type SessionInfo } from '@/api/pdfChat'

defineProps<{
  sessions: SessionInfo[]
  currentSessionId?: string
}>()

const emit = defineEmits<{
  select: [session: SessionInfo]
  deleted: [sessionId: string]
  renamed: [sessionId: string, newTitle: string]
  uploadRequested: []
}>()

const deletingId = ref<string | null>(null)
const editingId = ref<string | null>(null)
const editingTitle = ref('')
const savingId = ref<string | null>(null)

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diff = now.getTime() - date.getTime()

  if (diff < 60000) return 'Just now'
  if (diff < 3600000) return `${Math.floor(diff / 60000)} min ago`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)}h ago`
  if (diff < 604800000) return `${Math.floor(diff / 86400000)}d ago`
  return date.toLocaleDateString()
}

function startEdit(event: Event, session: SessionInfo) {
  event.stopPropagation()
  editingId.value = session.id
  editingTitle.value = session.title
}

async function saveTitle(session: SessionInfo) {
  const newTitle = editingTitle.value.trim()
  if (!newTitle || newTitle === session.title) {
    cancelEdit()
    return
  }

  savingId.value = session.id
  try {
    await renameSession(session.id, newTitle)
    emit('renamed', session.id, newTitle)
  } catch (e) {
    console.error('Rename failed:', e)
  } finally {
    savingId.value = null
    editingId.value = null
    editingTitle.value = ''
  }
}

function cancelEdit() {
  editingId.value = null
  editingTitle.value = ''
}

function handleKeyDown(event: KeyboardEvent, session: SessionInfo) {
  if (event.key === 'Enter') {
    event.preventDefault()
    saveTitle(session)
  } else if (event.key === 'Escape') {
    cancelEdit()
  }
}

async function handleDelete(event: Event, session: SessionInfo) {
  event.stopPropagation()

  if (!confirm(`Delete session "${session.title}"?`)) return

  deletingId.value = session.id
  try {
    await deleteSession(session.id)
    emit('deleted', session.id)
  } catch (e) {
    console.error('Delete failed:', e)
  } finally {
    deletingId.value = null
  }
}
</script>

<template>
  <div class="session-list">
    <!-- Upload Button -->
    <div class="upload-section">
      <button class="upload-btn" @click="emit('uploadRequested')">
        <span class="material-symbols-outlined">add</span>
        Upload PDF
      </button>
    </div>

    <!-- Empty State -->
    <div v-if="sessions.length === 0" class="empty-state">
      <span class="material-symbols-outlined text-muted" style="font-size: 40px;">folder_off</span>
      <p style="margin-top: 12px;">No sessions yet</p>
      <p class="text-muted" style="font-size: 0.8rem;">Upload a PDF to get started</p>
    </div>

    <!-- Session Cards -->
    <div
      v-for="session in sessions"
      :key="session.id"
      class="session-card"
      :class="{ active: session.id === currentSessionId }"
      @click="emit('select', session)"
    >
      <div class="session-icon">
        <span class="material-symbols-outlined">description</span>
      </div>
      <div class="session-info">
        <!-- Editable title -->
        <div v-if="editingId === session.id" class="title-edit" @click.stop>
          <input
            v-model="editingTitle"
            type="text"
            autofocus
            :disabled="savingId === session.id"
            @keydown="handleKeyDown($event, session)"
            @blur="saveTitle(session)"
          />
        </div>
        <div v-else class="session-title">{{ session.title }}</div>
        <div class="session-meta">
          <span>{{ session.page_count }} pages</span>
          <span class="dot">•</span>
          <span>{{ session.message_count }} messages</span>
        </div>
        <div class="session-date">{{ formatDate(session.created_at) }}</div>
      </div>
      <div class="session-actions" @click.stop>
        <button
          class="action-btn"
          :disabled="editingId === session.id"
          title="Rename"
          @click="startEdit($event, session)"
        >
          <span class="material-symbols-outlined">edit</span>
        </button>
        <button
          class="action-btn delete"
          :disabled="deletingId === session.id"
          title="Delete session"
          @click="handleDelete($event, session)"
        >
          <span v-if="deletingId === session.id" class="material-symbols-outlined spinning">sync</span>
          <span v-else class="material-symbols-outlined">delete</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.upload-section {
  padding: 8px;
  margin-bottom: 8px;
}

.upload-btn {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 16px;
  background: var(--c-primary);
  border: none;
  border-radius: 6px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}

.upload-btn:hover {
  opacity: 0.9;
}

.upload-btn .material-symbols-outlined {
  font-size: 18px;
}

.empty-state {
  text-align: center;
  padding: 40px 20px;
  color: var(--c-text-muted);
}

.session-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s ease;
  margin-bottom: 4px;
}

.session-card:hover {
  background: var(--bg-panel-hover);
}

.session-card.active {
  background: var(--c-primary-dim);
  border-left: 2px solid var(--c-primary);
  margin-left: -2px;
  padding-left: 14px;
}

.session-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-main);
  border-radius: 6px;
  flex-shrink: 0;
}

.session-icon .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

.session-info {
  flex: 1;
  min-width: 0;
}

.session-title {
  font-size: 0.9rem;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin-bottom: 4px;
}

.title-edit input {
  width: 100%;
  padding: 4px 8px;
  background: var(--bg-main);
  border: 1px solid var(--c-primary);
  border-radius: 4px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  outline: none;
}

.session-meta {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  display: flex;
  align-items: center;
  gap: 4px;
}

.session-meta .dot {
  opacity: 0.5;
}

.session-date {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-top: 2px;
}

.session-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.session-card:hover .session-actions {
  opacity: 1;
}

.action-btn {
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.action-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.action-btn.delete:hover:not(:disabled) {
  background: rgba(255, 62, 62, 0.2);
  color: var(--c-alert);
}

.action-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
