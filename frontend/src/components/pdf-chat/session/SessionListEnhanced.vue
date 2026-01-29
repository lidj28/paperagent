<script setup lang="ts">
/**
 * SessionListEnhanced - 增强版会话列表
 *
 * 功能：
 * - 搜索过滤
 * - 按时间分组（今天/本周/更早）
 * - 置顶功能
 * - 重命名
 * - 右键菜单
 */
import { ref, computed, nextTick } from 'vue'
import { deleteSession, type SessionInfo } from '@/api/pdfChat'

const props = defineProps<{
  sessions: SessionInfo[]
  currentSessionId?: string
}>()

const emit = defineEmits<{
  (e: 'select', session: SessionInfo): void
  (e: 'deleted', sessionId: string): void
  (e: 'rename', sessionId: string, newTitle: string): void
  (e: 'pin', sessionId: string, pinned: boolean): void
}>()

// Search
const searchQuery = ref('')

// Pinned sessions (stored locally for now)
const pinnedIds = ref<Set<string>>(new Set(
  JSON.parse(localStorage.getItem('pdfchat_pinned') || '[]')
))

// Context menu
const contextMenu = ref<{ visible: boolean; x: number; y: number; session: SessionInfo | null }>({
  visible: false, x: 0, y: 0, session: null
})

// Rename state
const renamingId = ref<string | null>(null)
const renameInput = ref<HTMLInputElement | null>(null)
const renameValue = ref('')

// Delete state
const deletingId = ref<string | null>(null)

// ── Computed ────────────────────────────────────────────────────────────────

const filteredSessions = computed(() => {
  if (!searchQuery.value.trim()) return props.sessions
  const q = searchQuery.value.toLowerCase()
  return props.sessions.filter(s =>
    s.title.toLowerCase().includes(q) ||
    s.filename.toLowerCase().includes(q)
  )
})

const groupedSessions = computed(() => {
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const weekAgo = new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000)

  const pinned: SessionInfo[] = []
  const todayList: SessionInfo[] = []
  const thisWeek: SessionInfo[] = []
  const earlier: SessionInfo[] = []

  for (const session of filteredSessions.value) {
    if (pinnedIds.value.has(session.id)) {
      pinned.push(session)
      continue
    }

    const date = new Date(session.created_at)
    if (date >= today) {
      todayList.push(session)
    } else if (date >= weekAgo) {
      thisWeek.push(session)
    } else {
      earlier.push(session)
    }
  }

  return { pinned, today: todayList, thisWeek, earlier }
})

// ── Methods ─────────────────────────────────────────────────────────────────

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diff = now.getTime() - date.getTime()

  if (diff < 60000) return 'Just now'
  if (diff < 3600000) return `${Math.floor(diff / 60000)}m ago`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)}h ago`
  if (diff < 604800000) return `${Math.floor(diff / 86400000)}d ago`
  return date.toLocaleDateString()
}

function isPinned(sessionId: string): boolean {
  return pinnedIds.value.has(sessionId)
}

function togglePin(session: SessionInfo) {
  if (pinnedIds.value.has(session.id)) {
    pinnedIds.value.delete(session.id)
  } else {
    pinnedIds.value.add(session.id)
  }
  localStorage.setItem('pdfchat_pinned', JSON.stringify([...pinnedIds.value]))
  emit('pin', session.id, pinnedIds.value.has(session.id))
  closeContextMenu()
}

// Context menu
function showContextMenu(event: MouseEvent, session: SessionInfo) {
  event.preventDefault()
  event.stopPropagation()
  contextMenu.value = {
    visible: true,
    x: event.clientX,
    y: event.clientY,
    session
  }
}

function closeContextMenu() {
  contextMenu.value.visible = false
  contextMenu.value.session = null
}

// Rename
function startRename(session: SessionInfo) {
  renamingId.value = session.id
  renameValue.value = session.title
  closeContextMenu()
  nextTick(() => {
    renameInput.value?.focus()
    renameInput.value?.select()
  })
}

function finishRename() {
  if (renamingId.value && renameValue.value.trim()) {
    emit('rename', renamingId.value, renameValue.value.trim())
  }
  renamingId.value = null
  renameValue.value = ''
}

function cancelRename() {
  renamingId.value = null
  renameValue.value = ''
}

// Delete
async function handleDelete(session: SessionInfo) {
  closeContextMenu()
  if (!confirm(`Delete "${session.title}"?`)) return

  deletingId.value = session.id
  try {
    await deleteSession(session.id)
    pinnedIds.value.delete(session.id)
    localStorage.setItem('pdfchat_pinned', JSON.stringify([...pinnedIds.value]))
    emit('deleted', session.id)
  } catch (e) {
    console.error('Delete failed:', e)
  } finally {
    deletingId.value = null
  }
}

// Click outside to close context menu
function handleClickOutside(event: MouseEvent) {
  const target = event.target as HTMLElement
  if (!target.closest('.context-menu')) {
    closeContextMenu()
  }
}

// Register click handler
if (typeof window !== 'undefined') {
  document.addEventListener('click', handleClickOutside)
}
</script>

<template>
  <div class="session-list-enhanced">
    <!-- Search Bar -->
    <div class="search-bar">
      <span class="material-symbols-outlined search-icon">search</span>
      <input
        v-model="searchQuery"
        type="text"
        placeholder="Search sessions..."
        class="search-input"
      />
      <button
        v-if="searchQuery"
        class="clear-btn"
        @click="searchQuery = ''"
      >
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>

    <!-- Sessions Container -->
    <div class="sessions-container">
      <!-- Empty State -->
      <div v-if="filteredSessions.length === 0" class="empty-state">
        <span class="material-symbols-outlined">{{ searchQuery ? 'search_off' : 'folder_off' }}</span>
        <p>{{ searchQuery ? 'No matching sessions' : 'No sessions yet' }}</p>
        <p class="hint">{{ searchQuery ? 'Try a different search' : 'Upload a PDF to get started' }}</p>
      </div>

      <template v-else>
        <!-- Pinned Section -->
        <div v-if="groupedSessions.pinned.length > 0" class="session-group">
          <div class="group-header">
            <span class="material-symbols-outlined">push_pin</span>
            Pinned
          </div>
          <SessionCard
            v-for="session in groupedSessions.pinned"
            :key="session.id"
            :session="session"
            :is-active="session.id === currentSessionId"
            :is-pinned="true"
            :is-renaming="renamingId === session.id"
            :is-deleting="deletingId === session.id"
            :rename-value="renameValue"
            @click="emit('select', session)"
            @contextmenu="showContextMenu($event, session)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- Today Section -->
        <div v-if="groupedSessions.today.length > 0" class="session-group">
          <div class="group-header">Today</div>
          <SessionCard
            v-for="session in groupedSessions.today"
            :key="session.id"
            :session="session"
            :is-active="session.id === currentSessionId"
            :is-pinned="false"
            :is-renaming="renamingId === session.id"
            :is-deleting="deletingId === session.id"
            :rename-value="renameValue"
            @click="emit('select', session)"
            @contextmenu="showContextMenu($event, session)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- This Week Section -->
        <div v-if="groupedSessions.thisWeek.length > 0" class="session-group">
          <div class="group-header">This Week</div>
          <SessionCard
            v-for="session in groupedSessions.thisWeek"
            :key="session.id"
            :session="session"
            :is-active="session.id === currentSessionId"
            :is-pinned="false"
            :is-renaming="renamingId === session.id"
            :is-deleting="deletingId === session.id"
            :rename-value="renameValue"
            @click="emit('select', session)"
            @contextmenu="showContextMenu($event, session)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- Earlier Section -->
        <div v-if="groupedSessions.earlier.length > 0" class="session-group">
          <div class="group-header">Earlier</div>
          <SessionCard
            v-for="session in groupedSessions.earlier"
            :key="session.id"
            :session="session"
            :is-active="session.id === currentSessionId"
            :is-pinned="false"
            :is-renaming="renamingId === session.id"
            :is-deleting="deletingId === session.id"
            :rename-value="renameValue"
            @click="emit('select', session)"
            @contextmenu="showContextMenu($event, session)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>
      </template>
    </div>

    <!-- Context Menu -->
    <Teleport to="body">
      <Transition name="fade">
        <div
          v-if="contextMenu.visible && contextMenu.session"
          class="context-menu"
          :style="{ left: contextMenu.x + 'px', top: contextMenu.y + 'px' }"
        >
          <button class="menu-item" @click="startRename(contextMenu.session!)">
            <span class="material-symbols-outlined">edit</span>
            Rename
          </button>
          <button class="menu-item" @click="togglePin(contextMenu.session!)">
            <span class="material-symbols-outlined">
              {{ isPinned(contextMenu.session!.id) ? 'push_pin' : 'push_pin' }}
            </span>
            {{ isPinned(contextMenu.session!.id) ? 'Unpin' : 'Pin to top' }}
          </button>
          <div class="menu-divider"></div>
          <button class="menu-item danger" @click="handleDelete(contextMenu.session!)">
            <span class="material-symbols-outlined">delete</span>
            Delete
          </button>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<!-- Session Card Sub-component -->
<script lang="ts">
const SessionCard = {
  name: 'SessionCard',
  props: {
    session: { type: Object, required: true },
    isActive: Boolean,
    isPinned: Boolean,
    isRenaming: Boolean,
    isDeleting: Boolean,
    renameValue: String
  },
  emits: ['click', 'contextmenu', 'update:rename-value', 'finish-rename', 'cancel-rename'],
  setup(props: any, { emit }: any) {
    const formatDate = (dateStr: string): string => {
      const date = new Date(dateStr)
      const now = new Date()
      const diff = now.getTime() - date.getTime()
      if (diff < 60000) return 'Just now'
      if (diff < 3600000) return `${Math.floor(diff / 60000)}m`
      if (diff < 86400000) return `${Math.floor(diff / 3600000)}h`
      if (diff < 604800000) return `${Math.floor(diff / 86400000)}d`
      return date.toLocaleDateString()
    }

    const handleKeydown = (e: KeyboardEvent) => {
      if (e.key === 'Enter') emit('finish-rename')
      if (e.key === 'Escape') emit('cancel-rename')
    }

    return { formatDate, handleKeydown }
  },
  template: `
    <div
      class="session-card"
      :class="{ active: isActive, pinned: isPinned, deleting: isDeleting }"
      @click="$emit('click')"
      @contextmenu="$emit('contextmenu', $event)"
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
          @input="$emit('update:rename-value', ($event.target as HTMLInputElement).value)"
          @blur="$emit('finish-rename')"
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
  `
}

// 注册组件 - Vue 3 需要这个来让 <script setup> 的模板识别 SessionCard
export default {
  components: { SessionCard }
}
</script>

<style scoped>
.session-list-enhanced {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* Search Bar */
.search-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
  background: var(--bg-panel, #111822);
}

.search-icon {
  font-size: 18px;
  color: var(--c-text-muted, #6b7280);
}

.search-input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.85rem;
}

.search-input::placeholder {
  color: var(--c-text-muted, #6b7280);
}

.clear-btn {
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 4px;
}

.clear-btn:hover {
  background: rgba(255, 255, 255, 0.1);
}

.clear-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Sessions Container */
.sessions-container {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

/* Empty State */
.empty-state {
  text-align: center;
  padding: 40px 20px;
  color: var(--c-text-muted, #6b7280);
}

.empty-state .material-symbols-outlined {
  font-size: 40px;
  opacity: 0.5;
}

.empty-state p {
  margin: 8px 0 0;
}

.empty-state .hint {
  font-size: 0.8rem;
  opacity: 0.7;
}

/* Session Group */
.session-group {
  margin-bottom: 16px;
}

.group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--c-text-muted, #6b7280);
}

.group-header .material-symbols-outlined {
  font-size: 14px;
}

/* Session Card */
.session-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.12s ease;
  margin-bottom: 2px;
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

/* Context Menu */
.context-menu {
  position: fixed;
  min-width: 160px;
  background: var(--bg-panel, #111822);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 8px;
  padding: 4px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
  z-index: 10000;
}

.menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.85rem;
  text-align: left;
  cursor: pointer;
  border-radius: 4px;
  transition: background 0.1s ease;
}

.menu-item:hover {
  background: rgba(255, 255, 255, 0.08);
}

.menu-item .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted, #6b7280);
}

.menu-item.danger:hover {
  background: rgba(255, 62, 62, 0.15);
  color: var(--c-alert, #ff3e3e);
}

.menu-item.danger:hover .material-symbols-outlined {
  color: var(--c-alert, #ff3e3e);
}

.menu-divider {
  height: 1px;
  background: var(--border-color, rgba(255, 255, 255, 0.08));
  margin: 4px 8px;
}

/* Transitions */
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s ease, transform 0.15s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
  transform: scale(0.95);
}
</style>
