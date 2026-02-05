<script setup lang="ts">
/**
 * DocumentList - PDF 文档列表组件
 *
 * 功能：
 * - 搜索过滤
 * - 按时间分组（今天/本周/更早/已归档）
 * - 置顶功能
 * - 标签管理
 * - 归档功能
 * - 重命名
 * - 右键菜单
 *
 * 这是"文件管理"组件，管理 PDF 文档库。
 * 与"会话管理"（聊天记录）分离。
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { deleteSession, type SessionInfo } from '@/api/pdfChat'
import { usePdfFileMetaStore } from '@/stores/pdfFileMeta'
import DocumentCard from './DocumentCard.vue'

// SessionInfo 在后端表示一个 PDF 文档
const props = defineProps<{
  documents: SessionInfo[]
  currentDocumentId?: string
}>()

const emit = defineEmits<{
  select: [document: SessionInfo]
  deleted: [documentId: string]
  rename: [documentId: string, newTitle: string]
  pin: [documentId: string, pinned: boolean]
  archive: [documentId: string, archived: boolean]
  tagsUpdated: [documentId: string, tags: string[]]
}>()

const metaStore = usePdfFileMetaStore()

// Search and filter
const searchQuery = ref('')
const selectedTags = ref<string[]>([])
const showArchived = ref(false)
const showTagFilter = ref(false)

// Context menu
const contextMenu = ref<{ visible: boolean; x: number; y: number; document: SessionInfo | null }>({
  visible: false, x: 0, y: 0, document: null
})

// Rename state
const renamingId = ref<string | null>(null)
const renameValue = ref('')

// Delete state
const deletingId = ref<string | null>(null)

// Delete confirm dialog
const deleteDialog = ref<{ visible: boolean; document: SessionInfo | null }>({
  visible: false, document: null
})

// Tag edit dialog
const tagDialog = ref<{ visible: boolean; document: SessionInfo | null }>({
  visible: false, document: null
})
const newTag = ref('')

// ── Computed ────────────────────────────────────────────────────────────────

// All available tags from metadata
const allTags = computed(() => metaStore.allTags)

const filteredDocuments = computed(() => {
  let result = props.documents

  // Filter archived
  if (!showArchived.value) {
    result = result.filter(d => !metaStore.isArchived(d.id))
  }

  // Filter by search query
  if (searchQuery.value.trim()) {
    const q = searchQuery.value.toLowerCase()
    result = result.filter(d =>
      d.title.toLowerCase().includes(q) ||
      d.filename.toLowerCase().includes(q)
    )
  }

  // Filter by selected tags
  if (selectedTags.value.length > 0) {
    result = result.filter(d => {
      const meta = metaStore.getMeta(d.id)
      return selectedTags.value.some(tag => meta.tags.includes(tag))
    })
  }

  return result
})

const groupedDocuments = computed(() => {
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const weekAgo = new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000)

  const pinned: SessionInfo[] = []
  const todayList: SessionInfo[] = []
  const thisWeek: SessionInfo[] = []
  const earlier: SessionInfo[] = []
  const archived: SessionInfo[] = []

  for (const doc of filteredDocuments.value) {
    // Check if archived
    if (metaStore.isArchived(doc.id)) {
      archived.push(doc)
      continue
    }

    // Check if pinned
    if (metaStore.isPinned(doc.id)) {
      pinned.push(doc)
      continue
    }

    const date = new Date(doc.created_at)
    if (date >= today) {
      todayList.push(doc)
    } else if (date >= weekAgo) {
      thisWeek.push(doc)
    } else {
      earlier.push(doc)
    }
  }

  return { pinned, today: todayList, thisWeek, earlier, archived }
})

// ── Methods ─────────────────────────────────────────────────────────────────

function isPinned(documentId: string): boolean {
  return metaStore.isPinned(documentId)
}

function togglePin(doc: SessionInfo) {
  const newPinned = metaStore.togglePin(doc.id)
  emit('pin', doc.id, newPinned)
  closeContextMenu()
}

function isArchived(documentId: string): boolean {
  return metaStore.isArchived(documentId)
}

function toggleArchive(doc: SessionInfo) {
  const archived = metaStore.isArchived(doc.id)
  if (archived) {
    metaStore.unarchive(doc.id)
  } else {
    metaStore.archive(doc.id)
  }
  emit('archive', doc.id, !archived)
  closeContextMenu()
}

function getDocumentTags(documentId: string): string[] {
  return metaStore.getMeta(documentId).tags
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
function openTagDialog(doc: SessionInfo) {
  tagDialog.value = { visible: true, document: doc }
  newTag.value = ''
  closeContextMenu()
}

function closeTagDialog() {
  tagDialog.value = { visible: false, document: null }
  newTag.value = ''
}

function addTag() {
  if (!newTag.value.trim() || !tagDialog.value.document) return
  const documentId = tagDialog.value.document.id
  metaStore.addTags(documentId, [newTag.value.trim()])
  emit('tagsUpdated', documentId, metaStore.getMeta(documentId).tags)
  newTag.value = ''
}

function removeTag(tag: string) {
  if (!tagDialog.value.document) return
  const documentId = tagDialog.value.document.id
  metaStore.removeTags(documentId, [tag])
  emit('tagsUpdated', documentId, metaStore.getMeta(documentId).tags)
}

function addSuggestedTag(tag: string) {
  if (!tagDialog.value.document) return
  const documentId = tagDialog.value.document.id
  metaStore.addTags(documentId, [tag])
  emit('tagsUpdated', documentId, metaStore.getMeta(documentId).tags)
}

// Context menu
function showContextMenu(event: MouseEvent, doc: SessionInfo) {
  event.preventDefault()
  event.stopPropagation()
  contextMenu.value = {
    visible: true,
    x: event.clientX,
    y: event.clientY,
    document: doc
  }
}

function closeContextMenu() {
  contextMenu.value.visible = false
  contextMenu.value.document = null
}

// Rename
function startRename(doc: SessionInfo) {
  renamingId.value = doc.id
  renameValue.value = doc.title
  closeContextMenu()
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
function showDeleteDialog(doc: SessionInfo) {
  closeContextMenu()
  deleteDialog.value = { visible: true, document: doc }
}

function cancelDelete() {
  deleteDialog.value = { visible: false, document: null }
}

async function confirmDelete() {
  const doc = deleteDialog.value.document
  if (!doc) return
  deleteDialog.value = { visible: false, document: null }

  deletingId.value = doc.id
  try {
    await deleteSession(doc.id)
    // Also delete local metadata
    metaStore.deleteMeta(doc.id)
    emit('deleted', doc.id)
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
onMounted(() => {
  document.addEventListener('click', handleClickOutside)
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
})
</script>

<template>
  <div class="document-list">
    <!-- Search Bar -->
    <div class="search-bar">
      <span class="material-symbols-outlined search-icon">search</span>
      <input
        v-model="searchQuery"
        type="text"
        placeholder="搜索文档..."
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

    <!-- Documents Container -->
    <div class="documents-container">
      <!-- Empty State -->
      <div v-if="filteredDocuments.length === 0" class="empty-state">
        <span class="material-symbols-outlined">{{ searchQuery ? 'search_off' : 'folder_off' }}</span>
        <p>{{ searchQuery ? '未找到匹配的文档' : '暂无文档' }}</p>
        <p class="hint">{{ searchQuery ? '尝试其他搜索词' : '上传 PDF 开始使用' }}</p>
      </div>

      <template v-else>
        <!-- Pinned Section -->
        <div v-if="groupedDocuments.pinned.length > 0" class="document-group">
          <div class="group-header">
            <span class="material-symbols-outlined">push_pin</span>
            置顶
          </div>
          <DocumentCard
            v-for="doc in groupedDocuments.pinned"
            :key="doc.id"
            :document="doc"
            :is-active="doc.id === currentDocumentId"
            :is-pinned="true"
            :is-renaming="renamingId === doc.id"
            :is-deleting="deletingId === doc.id"
            :rename-value="renameValue"
            :tags="getDocumentTags(doc.id)"
            @click="emit('select', doc)"
            @dblclick="startRename(doc)"
            @contextmenu="showContextMenu($event, doc)"
            @delete="showDeleteDialog(doc)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- Today Section -->
        <div v-if="groupedDocuments.today.length > 0" class="document-group">
          <div class="group-header">今天</div>
          <DocumentCard
            v-for="doc in groupedDocuments.today"
            :key="doc.id"
            :document="doc"
            :is-active="doc.id === currentDocumentId"
            :is-pinned="false"
            :is-renaming="renamingId === doc.id"
            :is-deleting="deletingId === doc.id"
            :rename-value="renameValue"
            :tags="getDocumentTags(doc.id)"
            @click="emit('select', doc)"
            @dblclick="startRename(doc)"
            @contextmenu="showContextMenu($event, doc)"
            @delete="showDeleteDialog(doc)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- This Week Section -->
        <div v-if="groupedDocuments.thisWeek.length > 0" class="document-group">
          <div class="group-header">本周</div>
          <DocumentCard
            v-for="doc in groupedDocuments.thisWeek"
            :key="doc.id"
            :document="doc"
            :is-active="doc.id === currentDocumentId"
            :is-pinned="false"
            :is-renaming="renamingId === doc.id"
            :is-deleting="deletingId === doc.id"
            :rename-value="renameValue"
            :tags="getDocumentTags(doc.id)"
            @click="emit('select', doc)"
            @dblclick="startRename(doc)"
            @contextmenu="showContextMenu($event, doc)"
            @delete="showDeleteDialog(doc)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- Earlier Section -->
        <div v-if="groupedDocuments.earlier.length > 0" class="document-group">
          <div class="group-header">更早</div>
          <DocumentCard
            v-for="doc in groupedDocuments.earlier"
            :key="doc.id"
            :document="doc"
            :is-active="doc.id === currentDocumentId"
            :is-pinned="false"
            :is-renaming="renamingId === doc.id"
            :is-deleting="deletingId === doc.id"
            :rename-value="renameValue"
            :tags="getDocumentTags(doc.id)"
            @click="emit('select', doc)"
            @dblclick="startRename(doc)"
            @contextmenu="showContextMenu($event, doc)"
            @delete="showDeleteDialog(doc)"
            @update:rename-value="renameValue = $event"
            @finish-rename="finishRename"
            @cancel-rename="cancelRename"
          />
        </div>

        <!-- Archived Section -->
        <div v-if="showArchived && groupedDocuments.archived.length > 0" class="document-group archived-group">
          <div class="group-header">
            <span class="material-symbols-outlined">archive</span>
            已归档
          </div>
          <DocumentCard
            v-for="doc in groupedDocuments.archived"
            :key="doc.id"
            :document="doc"
            :is-active="doc.id === currentDocumentId"
            :is-pinned="false"
            :is-archived="true"
            :is-renaming="renamingId === doc.id"
            :is-deleting="deletingId === doc.id"
            :rename-value="renameValue"
            :tags="getDocumentTags(doc.id)"
            @click="emit('select', doc)"
            @dblclick="startRename(doc)"
            @contextmenu="showContextMenu($event, doc)"
            @delete="showDeleteDialog(doc)"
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
          v-if="contextMenu.visible && contextMenu.document"
          class="context-menu"
          :style="{ left: contextMenu.x + 'px', top: contextMenu.y + 'px' }"
        >
          <button class="menu-item" @click="startRename(contextMenu.document!)">
            <span class="material-symbols-outlined">edit</span>
            重命名
          </button>
          <button class="menu-item" @click="openTagDialog(contextMenu.document!)">
            <span class="material-symbols-outlined">label</span>
            管理标签
          </button>
          <button class="menu-item" @click="togglePin(contextMenu.document!)">
            <span class="material-symbols-outlined">push_pin</span>
            {{ isPinned(contextMenu.document!.id) ? '取消置顶' : '置顶' }}
          </button>
          <button class="menu-item" @click="toggleArchive(contextMenu.document!)">
            <span class="material-symbols-outlined">
              {{ isArchived(contextMenu.document!.id) ? 'unarchive' : 'archive' }}
            </span>
            {{ isArchived(contextMenu.document!.id) ? '取消归档' : '归档' }}
          </button>
          <div class="menu-divider"></div>
          <button class="menu-item danger" @click="showDeleteDialog(contextMenu.document!)">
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
                  v-for="tag in getDocumentTags(tagDialog.document?.id || '')"
                  :key="tag"
                  class="tag-badge"
                >
                  {{ tag }}
                  <button class="remove-tag-btn" @click="removeTag(tag)">
                    <span class="material-symbols-outlined">close</span>
                  </button>
                </span>
                <span v-if="getDocumentTags(tagDialog.document?.id || '').length === 0" class="no-tags">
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
              <div v-if="allTags.filter(t => !getDocumentTags(tagDialog.document?.id || '').includes(t)).length > 0" class="suggested-tags">
                <span class="suggested-label">已有标签：</span>
                <button
                  v-for="tag in allTags.filter(t => !getDocumentTags(tagDialog.document?.id || '').includes(t))"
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
            <h3 class="dialog-title">删除文档</h3>
            <p class="dialog-message">
              确定要删除
              <strong>"{{ deleteDialog.document?.title }}"</strong>
              吗？此操作不可撤销。
            </p>
            <div class="dialog-actions">
              <button class="btn-cancel" @click="cancelDelete">取消</button>
              <button class="btn-delete" @click="confirmDelete">删除</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.document-list {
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
  padding: 10px 12px;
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

/* Filter Bar */
.filter-bar {
  display: flex;
  gap: 6px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.filter-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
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
  padding: 4px 10px;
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
  padding: 4px 10px;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  font-size: 0.7rem;
  cursor: pointer;
}

.clear-tags-btn:hover {
  color: var(--c-alert, #ff3e3e);
}

/* Documents Container */
.documents-container {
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
  font-size: 48px;
  opacity: 0.4;
}

.empty-state p {
  margin: 8px 0 0;
}

.empty-state .hint {
  font-size: 0.8rem;
  opacity: 0.7;
}

/* Document Group */
.document-group {
  margin-bottom: 16px;
}

.group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--c-text-muted, #6b7280);
}

.group-header .material-symbols-outlined {
  font-size: 14px;
}

/* Archived Group */
.archived-group {
  opacity: 0.7;
}

.archived-group .group-header {
  color: var(--c-warning, #ffb347);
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

/* Dialog styles */
.dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10001;
}

.delete-dialog {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 24px;
  width: 320px;
  text-align: center;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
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
  background: var(--bg-panel-hover);
  color: var(--c-text-main, #e6e6e6);
}

.btn-cancel:hover {
  opacity: 0.8;
}

.btn-delete {
  background: var(--c-alert, #ff3e3e);
  color: #fff;
}

.btn-delete:hover {
  background: #e63535;
}

/* Tag Dialog */
.tag-dialog {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  width: 320px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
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
  padding: 3px 8px;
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

.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-active .delete-dialog,
.modal-enter-active .tag-dialog,
.modal-leave-active .delete-dialog,
.modal-leave-active .tag-dialog {
  transition: transform 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .delete-dialog,
.modal-enter-from .tag-dialog {
  transform: scale(0.9);
}

.modal-leave-to .delete-dialog,
.modal-leave-to .tag-dialog {
  transform: scale(0.95);
}
</style>

<!-- Global styles for theme handling -->
<style>
[data-theme="light"] .dialog-overlay {
  background: transparent !important;
}
</style>
