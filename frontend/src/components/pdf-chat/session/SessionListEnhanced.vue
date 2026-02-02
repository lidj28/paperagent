<script setup lang="ts">
/**
 * SessionListEnhanced - 增强版会话列表
 *
 * 功能：
 * - 搜索过滤
 * - 按时间分组（今天/本周/更早/已归档）
 * - 置顶功能
 * - 标签管理
 * - 归档功能
 * - 重命名
 * - 右键菜单
 */
import { ref, computed, nextTick } from 'vue'
import { deleteSession, type SessionInfo } from '@/api/pdfChat'
import { usePdfSessionMetaStore } from '@/stores/pdfSessionMeta'
import SessionCard from './SessionCard.vue'

const props = defineProps<{
  sessions: SessionInfo[]
  currentSessionId?: string
}>()

const emit = defineEmits<{
  (e: 'select', session: SessionInfo): void
  (e: 'deleted', sessionId: string): void
  (e: 'rename', sessionId: string, newTitle: string): void
  (e: 'pin', sessionId: string, pinned: boolean): void
  (e: 'archive', sessionId: string, archived: boolean): void
  (e: 'tagsUpdated', sessionId: string, tags: string[]): void
}>()

const metaStore = usePdfSessionMetaStore()

// Search and filter
const searchQuery = ref('')
const selectedTags = ref<string[]>([])
const showArchived = ref(false)
const showTagFilter = ref(false)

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

// Delete confirm dialog
const deleteDialog = ref<{ visible: boolean; session: SessionInfo | null }>({
  visible: false, session: null
})

// Tag edit dialog
const tagDialog = ref<{ visible: boolean; session: SessionInfo | null }>({
  visible: false, session: null
})
const newTag = ref('')

// ── Computed ────────────────────────────────────────────────────────────────

// All available tags from metadata
const allTags = computed(() => metaStore.allTags)

const filteredSessions = computed(() => {
  let result = props.sessions

  // Filter archived
  if (!showArchived.value) {
    result = result.filter(s => !metaStore.isArchived(s.id))
  }

  // Filter by search query
  if (searchQuery.value.trim()) {
    const q = searchQuery.value.toLowerCase()
    result = result.filter(s =>
      s.title.toLowerCase().includes(q) ||
      s.filename.toLowerCase().includes(q)
    )
  }

  // Filter by selected tags
  if (selectedTags.value.length > 0) {
    result = result.filter(s => {
      const meta = metaStore.getMeta(s.id)
      return selectedTags.value.some(tag => meta.tags.includes(tag))
    })
  }

  return result
})

const groupedSessions = computed(() => {
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const weekAgo = new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000)

  const pinned: SessionInfo[] = []
  const todayList: SessionInfo[] = []
  const thisWeek: SessionInfo[] = []
  const earlier: SessionInfo[] = []
  const archived: SessionInfo[] = []

  for (const session of filteredSessions.value) {
    // Check if archived
    if (metaStore.isArchived(session.id)) {
      archived.push(session)
      continue
    }

    // Check if pinned
    if (metaStore.isPinned(session.id)) {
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

  return { pinned, today: todayList, thisWeek, earlier, archived }
})

// ── Methods ─────────────────────────────────────────────────────────────────

function isPinned(sessionId: string): boolean {
  return metaStore.isPinned(sessionId)
}

function togglePin(session: SessionInfo) {
  const newPinned = metaStore.togglePin(session.id)
  emit('pin', session.id, newPinned)
  closeContextMenu()
}

function isArchived(sessionId: string): boolean {
  return metaStore.isArchived(sessionId)
}

function toggleArchive(session: SessionInfo) {
  const archived = metaStore.isArchived(session.id)
  if (archived) {
    metaStore.unarchive(session.id)
  } else {
    metaStore.archive(session.id)
  }
  emit('archive', session.id, !archived)
  closeContextMenu()
}

function getSessionTags(sessionId: string): string[] {
  return metaStore.getMeta(sessionId).tags
}

function toggleTagFilter(tag: string) {
  const index = selectedTags.value.indexOf(tag)
  if (index === -1) {
    selectedTags.value.push(tag)
  } else {
    selectedTags.value.splice(index, 1)
  }
}

function clearTagFilter() {
  selectedTags.value = []
}

// Tag management
function openTagDialog(session: SessionInfo) {
  tagDialog.value = { visible: true, session }
  newTag.value = ''
  closeContextMenu()
}

function closeTagDialog() {
  tagDialog.value = { visible: false, session: null }
  newTag.value = ''
}

function addTag() {
  if (!newTag.value.trim() || !tagDialog.value.session) return
  const sessionId = tagDialog.value.session.id
  metaStore.addTags(sessionId, [newTag.value.trim()])
  emit('tagsUpdated', sessionId, metaStore.getMeta(sessionId).tags)
  newTag.value = ''
}

function removeTag(tag: string) {
  if (!tagDialog.value.session) return
  const sessionId = tagDialog.value.session.id
  metaStore.removeTags(sessionId, [tag])
  emit('tagsUpdated', sessionId, metaStore.getMeta(sessionId).tags)
}

function addSuggestedTag(tag: string) {
  if (!tagDialog.value.session) return
  const sessionId = tagDialog.value.session.id
  metaStore.addTags(sessionId, [tag])
  emit('tagsUpdated', sessionId, metaStore.getMeta(sessionId).tags)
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
function showDeleteDialog(session: SessionInfo) {
  closeContextMenu()
  deleteDialog.value = { visible: true, session }
}

function cancelDelete() {
  deleteDialog.value = { visible: false, session: null }
}

async function confirmDelete() {
  const session = deleteDialog.value.session
  if (!session) return
  deleteDialog.value = { visible: false, session: null }

  deletingId.value = session.id
  try {
    await deleteSession(session.id)
    // Also delete local metadata
    metaStore.deleteMeta(session.id)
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
  if (!target.closest('.context-menu') && !target.closest('.tag-dialog')) {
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

    <!-- Filter Bar -->
    <div class="filter-bar">
      <button
        class="filter-btn"
        :class="{ active: showTagFilter }"
        @click="showTagFilter = !showTagFilter"
      >
        <span class="material-symbols-outlined">label</span>
        标签
        <span v-if="selectedTags.length" class="badge">{{ selectedTags.length }}</span>
      </button>
      <button
        class="filter-btn"
        :class="{ active: showArchived }"
        @click="showArchived = !showArchived"
      >
        <span class="material-symbols-outlined">{{ showArchived ? 'inventory_2' : 'archive' }}</span>
        {{ showArchived ? '显示全部' : '已归档' }}
      </button>
    </div>

    <!-- Tag Filter Panel -->
    <div v-if="showTagFilter && allTags.length > 0" class="tag-filter-panel">
      <div class="tag-chips">
        <button
          v-for="tag in allTags"
          :key="tag"
          class="tag-chip"
          :class="{ selected: selectedTags.includes(tag) }"
          @click="toggleTagFilter(tag)"
        >
          {{ tag }}
        </button>
      </div>
      <button v-if="selectedTags.length" class="clear-tags-btn" @click="clearTagFilter">
        清除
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
            :tags="getSessionTags(session.id)"
            @click="emit('select', session)"
            @dblclick="startRename(session)"
            @contextmenu="showContextMenu($event, session)"
            @delete="showDeleteDialog(session)"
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
            :tags="getSessionTags(session.id)"
            @click="emit('select', session)"
            @dblclick="startRename(session)"
            @contextmenu="showContextMenu($event, session)"
            @delete="showDeleteDialog(session)"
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
            :tags="getSessionTags(session.id)"
            @click="emit('select', session)"
            @dblclick="startRename(session)"
            @contextmenu="showContextMenu($event, session)"
            @delete="showDeleteDialog(session)"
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
            :tags="getSessionTags(session.id)"
            @click="emit('select', session)"
            @dblclick="startRename(session)"
            @contextmenu="showContextMenu($event, session)"
            @delete="showDeleteDialog(session)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- Archived Section -->
        <div v-if="showArchived && groupedSessions.archived.length > 0" class="session-group archived-group">
          <div class="group-header">
            <span class="material-symbols-outlined">archive</span>
            已归档
          </div>
          <SessionCard
            v-for="session in groupedSessions.archived"
            :key="session.id"
            :session="session"
            :is-active="session.id === currentSessionId"
            :is-pinned="false"
            :is-archived="true"
            :is-renaming="renamingId === session.id"
            :is-deleting="deletingId === session.id"
            :rename-value="renameValue"
            :tags="getSessionTags(session.id)"
            @click="emit('select', session)"
            @dblclick="startRename(session)"
            @contextmenu="showContextMenu($event, session)"
            @delete="showDeleteDialog(session)"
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
            重命名
          </button>
          <button class="menu-item" @click="openTagDialog(contextMenu.session!)">
            <span class="material-symbols-outlined">label</span>
            管理标签
          </button>
          <button class="menu-item" @click="togglePin(contextMenu.session!)">
            <span class="material-symbols-outlined">push_pin</span>
            {{ isPinned(contextMenu.session!.id) ? '取消置顶' : '置顶' }}
          </button>
          <button class="menu-item" @click="toggleArchive(contextMenu.session!)">
            <span class="material-symbols-outlined">
              {{ isArchived(contextMenu.session!.id) ? 'unarchive' : 'archive' }}
            </span>
            {{ isArchived(contextMenu.session!.id) ? '取消归档' : '归档' }}
          </button>
          <div class="menu-divider"></div>
          <button class="menu-item danger" @click="showDeleteDialog(contextMenu.session!)">
            <span class="material-symbols-outlined">delete</span>
            删除
          </button>
        </div>
      </Transition>
    </Teleport>

    <!-- Tag Management Dialog -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="tagDialog.visible" class="dialog-overlay" @click.self="closeTagDialog">
          <div class="tag-dialog">
            <div class="dialog-header">
              <h3>管理标签</h3>
              <button class="close-dialog-btn" @click="closeTagDialog">
                <span class="material-symbols-outlined">close</span>
              </button>
            </div>
            <div class="dialog-body">
              <!-- Current tags -->
              <div class="current-tags">
                <span
                  v-for="tag in getSessionTags(tagDialog.session?.id || '')"
                  :key="tag"
                  class="tag-badge"
                >
                  {{ tag }}
                  <button class="remove-tag-btn" @click="removeTag(tag)">
                    <span class="material-symbols-outlined">close</span>
                  </button>
                </span>
                <span v-if="getSessionTags(tagDialog.session?.id || '').length === 0" class="no-tags">
                  暂无标签
                </span>
              </div>
              <!-- Add new tag -->
              <div class="add-tag-row">
                <input
                  v-model="newTag"
                  type="text"
                  placeholder="输入新标签..."
                  @keydown.enter="addTag"
                />
                <button class="add-tag-btn" :disabled="!newTag.trim()" @click="addTag">
                  <span class="material-symbols-outlined">add</span>
                </button>
              </div>
              <!-- Suggested tags -->
              <div v-if="allTags.filter(t => !getSessionTags(tagDialog.session?.id || '').includes(t)).length > 0" class="suggested-tags">
                <span class="suggested-label">已有标签：</span>
                <button
                  v-for="tag in allTags.filter(t => !getSessionTags(tagDialog.session?.id || '').includes(t))"
                  :key="tag"
                  class="suggested-tag"
                  @click="addSuggestedTag(tag)"
                >
                  {{ tag }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>

    <!-- Delete Confirmation Dialog -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="deleteDialog.visible" class="dialog-overlay" @click.self="cancelDelete">
          <div class="delete-dialog">
            <div class="dialog-icon">
              <span class="material-symbols-outlined">warning</span>
            </div>
            <h3 class="dialog-title">Delete Session</h3>
            <p class="dialog-message">
              Are you sure you want to delete
              <strong>"{{ deleteDialog.session?.title }}"</strong>?
              This action cannot be undone.
            </p>
            <div class="dialog-actions">
              <button class="btn-cancel" @click="cancelDelete">Cancel</button>
              <button class="btn-delete" @click="confirmDelete">Delete</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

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

/* Delete Dialog */
.dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10001;
}

.delete-dialog {
  background: var(--bg-panel, #111822);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 12px;
  padding: 24px;
  width: 320px;
  text-align: center;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.5);
}

.dialog-icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 62, 62, 0.12);
  border-radius: 50%;
}

.dialog-icon .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-alert, #ff3e3e);
}

.dialog-title {
  margin: 0 0 8px;
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main, #e6e6e6);
}

.dialog-message {
  margin: 0 0 20px;
  font-size: 0.85rem;
  color: var(--c-text-muted, #6b7280);
  line-height: 1.5;
}

.dialog-message strong {
  color: var(--c-text-main, #e6e6e6);
}

.dialog-actions {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.btn-cancel,
.btn-delete {
  padding: 8px 20px;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  border: none;
  transition: all 0.15s ease;
}

.btn-cancel {
  background: rgba(255, 255, 255, 0.08);
  color: var(--c-text-main, #e6e6e6);
}

.btn-cancel:hover {
  background: rgba(255, 255, 255, 0.14);
}

.btn-delete {
  background: var(--c-alert, #ff3e3e);
  color: #fff;
}

.btn-delete:hover {
  background: #e63535;
}

/* Modal transition */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-active .delete-dialog,
.modal-leave-active .delete-dialog {
  transition: transform 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .delete-dialog {
  transform: scale(0.9);
}

.modal-leave-to .delete-dialog {
  transform: scale(0.95);
}

/* Filter Bar */
.filter-bar {
  display: flex;
  gap: 6px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.filter-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: transparent;
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 6px;
  color: var(--c-text-muted, #6b7280);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.filter-btn:hover {
  border-color: var(--c-primary, #00f2ff);
  color: var(--c-primary, #00f2ff);
}

.filter-btn.active {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  border-color: var(--c-primary, #00f2ff);
  color: var(--c-primary, #00f2ff);
}

.filter-btn .material-symbols-outlined {
  font-size: 14px;
}

.filter-btn .badge {
  background: var(--c-primary, #00f2ff);
  color: var(--bg-main, #0a0e14);
  font-size: 0.65rem;
  padding: 1px 5px;
  border-radius: 8px;
  font-weight: 600;
}

/* Tag Filter Panel */
.tag-filter-panel {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-main, #0a0e14);
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.tag-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  flex: 1;
}

.tag-chip {
  padding: 3px 8px;
  background: var(--bg-panel, #111822);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 12px;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.7rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.tag-chip:hover {
  border-color: var(--c-primary, #00f2ff);
}

.tag-chip.selected {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  border-color: var(--c-primary, #00f2ff);
  color: var(--c-primary, #00f2ff);
}

.clear-tags-btn {
  padding: 3px 8px;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  font-size: 0.7rem;
  cursor: pointer;
}

.clear-tags-btn:hover {
  color: var(--c-alert, #ff3e3e);
}

/* Tag Dialog */
.tag-dialog {
  background: var(--bg-panel, #111822);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 12px;
  width: 320px;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.5);
  overflow: hidden;
}

.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.dialog-header h3 {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main, #e6e6e6);
}

.close-dialog-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 4px;
}

.close-dialog-btn:hover {
  background: rgba(255, 255, 255, 0.1);
}

.close-dialog-btn .material-symbols-outlined {
  font-size: 18px;
}

.dialog-body {
  padding: 16px;
}

.current-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 32px;
  margin-bottom: 12px;
}

.no-tags {
  color: var(--c-text-muted, #6b7280);
  font-size: 0.8rem;
}

.tag-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  border-radius: 12px;
  color: var(--c-primary, #00f2ff);
  font-size: 0.75rem;
}

.remove-tag-btn {
  width: 14px;
  height: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: inherit;
  cursor: pointer;
  padding: 0;
  opacity: 0.7;
}

.remove-tag-btn:hover {
  opacity: 1;
}

.remove-tag-btn .material-symbols-outlined {
  font-size: 12px;
}

.add-tag-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.add-tag-row input {
  flex: 1;
  padding: 8px 12px;
  background: var(--bg-main, #0a0e14);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 6px;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.85rem;
  outline: none;
}

.add-tag-row input:focus {
  border-color: var(--c-primary, #00f2ff);
}

.add-tag-row input::placeholder {
  color: var(--c-text-muted, #6b7280);
}

.add-tag-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary, #00f2ff);
  border: none;
  border-radius: 6px;
  color: var(--bg-main, #0a0e14);
  cursor: pointer;
  transition: opacity 0.15s ease;
}

.add-tag-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.add-tag-btn .material-symbols-outlined {
  font-size: 18px;
}

.suggested-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.suggested-label {
  font-size: 0.7rem;
  color: var(--c-text-muted, #6b7280);
  margin-right: 4px;
}

.suggested-tag {
  padding: 2px 8px;
  background: var(--bg-main, #0a0e14);
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 10px;
  color: var(--c-text-main, #e6e6e6);
  font-size: 0.7rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.suggested-tag:hover {
  border-color: var(--c-primary, #00f2ff);
  color: var(--c-primary, #00f2ff);
}

/* Archived Group */
.archived-group {
  opacity: 0.7;
}

.archived-group .group-header {
  color: var(--c-warning, #ffb347);
}

/* Also apply tag-dialog transition */
.modal-enter-active .tag-dialog,
.modal-leave-active .tag-dialog {
  transition: transform 0.2s ease;
}

.modal-enter-from .tag-dialog {
  transform: scale(0.9);
}

.modal-leave-to .tag-dialog {
  transform: scale(0.95);
}
</style>
