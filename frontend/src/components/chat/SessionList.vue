<script setup lang="ts">
/**
 * Session List Component
 * Manage chat sessions: create, switch, delete, archive
 */
import { ref, computed } from 'vue'
import { useMessagesStore } from '@/stores/messages'
import SessionTags from './SessionTags.vue'
import type { ChatSession } from '@/types/message'

const props = defineProps<{
  currentSessionId?: string | null
  sessionType?: 'pdf_chat' | 'general_chat'
}>()

const emit = defineEmits<{
  'select': [sessionId: string]
  'create': [session: ChatSession]
  'close': []
}>()

const store = useMessagesStore()

// State
const searchQuery = ref('')
const showArchived = ref(false)
const editingSessionId = ref<string | null>(null)
const editingTitle = ref('')

// Filtered sessions
const filteredSessions = computed(() => {
  let sessions = store.searchSessions({
    text: searchQuery.value || undefined,
    type: props.sessionType,
    includeArchived: showArchived.value,
  })

  // Separate active and archived
  if (!showArchived.value) {
    sessions = sessions.filter(s => !s.archived)
  }

  return sessions
})

// Archived sessions count
const archivedCount = computed(() => {
  return store.getArchivedSessions().filter(s =>
    !props.sessionType || s.type === props.sessionType
  ).length
})

// Create new session
function createNewSession() {
  const session = store.createSession({
    title: '新对话',
    type: props.sessionType || 'general_chat',
  })
  emit('create', session)
  emit('select', session.id)
}

// Select session
function selectSession(sessionId: string) {
  emit('select', sessionId)
}

// Start editing title
function startEditTitle(session: ChatSession) {
  editingSessionId.value = session.id
  editingTitle.value = session.title
}

// Save title
function saveTitle() {
  if (editingSessionId.value && editingTitle.value.trim()) {
    store.updateSession(editingSessionId.value, { title: editingTitle.value.trim() })
  }
  editingSessionId.value = null
  editingTitle.value = ''
}

// Cancel editing
function cancelEdit() {
  editingSessionId.value = null
  editingTitle.value = ''
}

// Delete session
function deleteSession(sessionId: string) {
  if (confirm('确定要删除这个会话吗？此操作不可撤销。')) {
    store.deleteSession(sessionId)
    if (props.currentSessionId === sessionId) {
      // Select another session or emit close
      const remaining = filteredSessions.value.filter(s => s.id !== sessionId)
      if (remaining.length > 0) {
        emit('select', remaining[0].id)
      }
    }
  }
}

// Archive/unarchive session
function toggleArchive(session: ChatSession) {
  if (session.archived) {
    store.unarchiveSession(session.id)
  } else {
    store.archiveSession(session.id)
  }
}

// Pin/unpin session
function togglePin(session: ChatSession) {
  store.pinSession(session.id, !session.pinned)
}

// Format date
function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diff = now.getTime() - date.getTime()
  const days = Math.floor(diff / (1000 * 60 * 60 * 24))

  if (days === 0) {
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
  } else if (days === 1) {
    return '昨天'
  } else if (days < 7) {
    return `${days}天前`
  } else {
    return date.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
  }
}

// Handle tags update
function handleTagsUpdate(_sessionId: string, _tags: string[]) {
  // Tags are already updated by SessionTags component
}
</script>

<template>
  <div class="session-list">
    <!-- Header -->
    <div class="list-header">
      <h3>
        <span class="material-symbols-outlined">forum</span>
        会话列表
      </h3>
      <button class="close-btn" @click="emit('close')">
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>

    <!-- Search and actions -->
    <div class="list-toolbar">
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索会话..."
        />
      </div>
      <button class="new-btn" @click="createNewSession">
        <span class="material-symbols-outlined">add</span>
        新建
      </button>
    </div>

    <!-- Filter tabs -->
    <div class="filter-tabs">
      <button
        class="tab"
        :class="{ active: !showArchived }"
        @click="showArchived = false"
      >
        活跃 ({{ filteredSessions.length }})
      </button>
      <button
        class="tab"
        :class="{ active: showArchived }"
        @click="showArchived = true"
      >
        已归档 ({{ archivedCount }})
      </button>
    </div>

    <!-- Session list -->
    <div class="sessions-container">
      <div v-if="filteredSessions.length === 0" class="empty-state">
        <span class="material-symbols-outlined">chat_bubble_outline</span>
        <p v-if="searchQuery">未找到匹配的会话</p>
        <p v-else-if="showArchived">没有已归档的会话</p>
        <p v-else>还没有会话，点击"新建"开始</p>
      </div>

      <div
        v-for="session in filteredSessions"
        :key="session.id"
        class="session-item"
        :class="{
          active: session.id === currentSessionId,
          archived: session.archived,
          pinned: session.pinned
        }"
        @click="selectSession(session.id)"
      >
        <!-- Pin indicator -->
        <div v-if="session.pinned" class="pin-indicator">
          <span class="material-symbols-outlined">push_pin</span>
        </div>

        <!-- Session info -->
        <div class="session-info">
          <!-- Title (editable) -->
          <div v-if="editingSessionId === session.id" class="title-edit" @click.stop>
            <input
              v-model="editingTitle"
              type="text"
              autofocus
              @keydown.enter="saveTitle"
              @keydown.escape="cancelEdit"
              @blur="saveTitle"
            />
          </div>
          <div v-else class="session-title">
            <span class="material-symbols-outlined type-icon">
              {{ session.type === 'pdf_chat' ? 'picture_as_pdf' : 'chat' }}
            </span>
            {{ session.title }}
          </div>

          <!-- Meta info -->
          <div class="session-meta">
            <span class="message-count">
              <span class="material-symbols-outlined">chat_bubble</span>
              {{ session.messageCount }}
            </span>
            <span class="session-date">{{ formatDate(session.lastMessageAt || session.createdAt) }}</span>
          </div>

          <!-- Tags -->
          <SessionTags
            v-if="session.tags?.length || editingSessionId === session.id"
            :session-id="session.id"
            :tags="session.tags || []"
            @click.stop
            @update:tags="(tags) => handleTagsUpdate(session.id, tags)"
          />
        </div>

        <!-- Actions -->
        <div class="session-actions" @click.stop>
          <button
            class="action-btn"
            :title="session.pinned ? '取消置顶' : '置顶'"
            @click="togglePin(session)"
          >
            <span class="material-symbols-outlined">
              {{ session.pinned ? 'push_pin' : 'push_pin' }}
            </span>
          </button>
          <button
            class="action-btn"
            title="编辑标题"
            @click="startEditTitle(session)"
          >
            <span class="material-symbols-outlined">edit</span>
          </button>
          <button
            class="action-btn"
            :title="session.archived ? '取消归档' : '归档'"
            @click="toggleArchive(session)"
          >
            <span class="material-symbols-outlined">
              {{ session.archived ? 'unarchive' : 'archive' }}
            </span>
          </button>
          <button
            class="action-btn delete"
            title="删除"
            @click="deleteSession(session.id)"
          >
            <span class="material-symbols-outlined">delete</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.session-list {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-card);
  border-radius: 8px;
  overflow: hidden;
}

/* Header */
.list-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid var(--c-border);
}

.list-header h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
}

.list-header h3 .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

.close-btn {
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
  transition: all 0.15s ease;
}

.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

/* Toolbar */
.list-toolbar {
  display: flex;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--c-border);
}

.search-box {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-box input {
  flex: 1;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
}

.search-box input::placeholder {
  color: var(--c-text-muted);
}

.new-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: var(--c-primary);
  border: none;
  border-radius: 6px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}

.new-btn:hover {
  opacity: 0.9;
}

.new-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Filter tabs */
.filter-tabs {
  display: flex;
  gap: 4px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--c-border);
}

.tab {
  padding: 6px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.tab:hover {
  background: var(--bg-main);
}

.tab.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

/* Sessions container */
.sessions-container {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  color: var(--c-text-muted);
  text-align: center;
}

.empty-state .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.5;
  margin-bottom: 12px;
}

.empty-state p {
  margin: 0;
  font-size: 0.9rem;
}

/* Session item */
.session-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
  position: relative;
}

.session-item:hover {
  background: var(--bg-main);
}

.session-item.active {
  background: var(--c-primary-dim);
}

.session-item.archived {
  opacity: 0.7;
}

.session-item.pinned {
  border-left: 3px solid var(--c-primary);
}

.pin-indicator {
  position: absolute;
  top: 4px;
  right: 4px;
  color: var(--c-primary);
}

.pin-indicator .material-symbols-outlined {
  font-size: 14px;
}

.session-info {
  flex: 1;
  min-width: 0;
}

.session-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  font-size: 0.9rem;
  color: var(--c-text-main);
  margin-bottom: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.type-icon {
  font-size: 16px;
  color: var(--c-text-muted);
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
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
}

.message-count {
  display: flex;
  align-items: center;
  gap: 4px;
}

.message-count .material-symbols-outlined {
  font-size: 14px;
}

/* Session actions */
.session-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.session-item:hover .session-actions {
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

.action-btn:hover {
  background: var(--bg-card);
  color: var(--c-primary);
}

.action-btn.delete:hover {
  color: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}
</style>
