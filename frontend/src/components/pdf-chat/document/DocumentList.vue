<script setup lang="ts">
/**
 * DocumentList - PDF 文档库
 *
 * 资源管理器式的文档库：
 * - 上部 = 文件夹树（分级，单归属）+ 全部/未分类/已归档 伪节点
 * - 下部 = 当前筛选下的文档列表，支持 文件夹视图 / 时间视图 切换
 * - 标签（分类，多归属）多选筛选，并可全局重命名/删除
 * - 拖拽：文档卡拖到文件夹节点即归类，拖到"未分类"即移出
 *
 * 归属数据全部走后端（stores/documentLibrary），乐观更新 + 失败回滚。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { deleteSession, type SessionInfo } from '@/api/pdfChat'
import { useDocumentLibraryStore } from '@/stores/documentLibrary'
import DocumentCard from './DocumentCard.vue'
import FolderTree from './FolderTree.vue'
import { folderUi, resetDrag, startCreateFolder } from './folderTreeUi'

// SessionInfo 在后端表示一个 PDF 文档
const props = defineProps<{
  documents: SessionInfo[]
  currentDocumentId?: string
}>()

const emit = defineEmits<{
  select: [document: SessionInfo]
  deleted: [documentId: string]
  rename: [documentId: string, newTitle: string]
}>()

const store = useDocumentLibraryStore()

const VIEW_KEY = 'pdfchat_doc_view'

// Search and filter
const searchQuery = ref('')
const showTagFilter = ref(false)
const viewMode = ref<'folder' | 'time'>(
  localStorage.getItem(VIEW_KEY) === 'time' ? 'time' : 'folder'
)

// Context menu
const contextMenu = ref<{ visible: boolean; x: number; y: number; document: SessionInfo | null }>({
  visible: false, x: 0, y: 0, document: null
})

// Rename / delete state
const renamingId = ref<string | null>(null)
const renameValue = ref('')
const deletingId = ref<string | null>(null)
const deleteDialog = ref<{ visible: boolean; document: SessionInfo | null }>({
  visible: false, document: null
})

// Tag edit dialog（单个文档）
const tagDialog = ref<{ visible: boolean; document: SessionInfo | null }>({
  visible: false, document: null
})
const newTag = ref('')

// 标签全局管理
const tagMenu = ref<{ visible: boolean; x: number; y: number; tag: string }>({
  visible: false, x: 0, y: 0, tag: ''
})
const tagRenameTarget = ref<string | null>(null)
const tagRenameValue = ref('')
const tagDeleteTarget = ref<string | null>(null)

// ── Computed ────────────────────────────────────────────────────────────────

const allTags = computed(() => store.tags)

/** 先按搜索词过滤，再交给 store 按 文件夹/标签/归档 过滤 */
const filteredDocuments = computed(() => {
  let result = props.documents
  const q = searchQuery.value.trim().toLowerCase()
  if (q) {
    result = result.filter(d =>
      d.title.toLowerCase().includes(q) || d.filename.toLowerCase().includes(q)
    )
  }
  return store.filterDocuments(result)
})

/** 文件夹视图：单列，置顶在前 */
const sortedDocuments = computed(() =>
  [...filteredDocuments.value].sort((a, b) => {
    const pa = store.isPinned(a.id) ? 1 : 0
    const pb = store.isPinned(b.id) ? 1 : 0
    if (pa !== pb) return pb - pa
    return new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  })
)

/** 时间视图：置顶 / 今天 / 本周 / 更早（归档筛选下只有一组） */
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
    if (store.isArchived(doc.id)) {
      archived.push(doc)
      continue
    }
    if (store.isPinned(doc.id)) {
      pinned.push(doc)
      continue
    }
    const date = new Date(doc.created_at)
    if (date >= today) todayList.push(doc)
    else if (date >= weekAgo) thisWeek.push(doc)
    else earlier.push(doc)
  }

  return { pinned, today: todayList, thisWeek, earlier, archived }
})

const scopeLabel = computed(() => {
  if (store.scope === 'all') return '全部文档'
  if (store.scope === 'uncategorized') return '未分类'
  if (store.scope === 'archived') return '已归档'
  return store.folderName(store.selectedFolderId) || '文件夹'
})

// ── 视图 / 面板 ─────────────────────────────────────────────────────────────

function setViewMode(mode: 'folder' | 'time') {
  viewMode.value = mode
  localStorage.setItem(VIEW_KEY, mode)
}

/** 面板头部的"新建文件夹"入口；startCreateFolder 内部会自动展开文件夹区 */
function startCreateRootFolder() {
  startCreateFolder(null)
}

defineExpose({ startCreateRootFolder })

// ── 文档归属 ────────────────────────────────────────────────────────────────

function getDocumentTags(documentId: string): string[] {
  return store.getTags(documentId)
}

function folderNameOf(documentId: string): string {
  return store.folderName(store.getMeta(documentId).folder_id)
}

function isPinned(documentId: string): boolean {
  return store.isPinned(documentId)
}

function isArchived(documentId: string): boolean {
  return store.isArchived(documentId)
}

async function togglePin(doc: SessionInfo) {
  closeContextMenu()
  await store.togglePin(doc.id)
}

async function toggleArchive(doc: SessionInfo) {
  closeContextMenu()
  await store.toggleArchive(doc.id)
}

async function removeFromFolder(doc: SessionInfo) {
  closeContextMenu()
  await store.setDocumentFolder(doc.id, null)
}

// ── 拖拽 ────────────────────────────────────────────────────────────────────

function onCardDragStart(event: DragEvent, doc: SessionInfo) {
  folderUi.dragging = { type: 'document', id: doc.id }
  event.dataTransfer?.setData('text/plain', doc.id)
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}

// ── 标签筛选 ────────────────────────────────────────────────────────────────

function toggleTagFilter(tag: string) {
  store.toggleTag(tag)
}

function clearTagFilter() {
  store.clearTagFilter()
}

function showTagMenu(event: MouseEvent, tag: string) {
  event.preventDefault()
  event.stopPropagation()
  tagMenu.value = { visible: true, x: event.clientX, y: event.clientY, tag }
}

function closeTagMenu() {
  tagMenu.value.visible = false
  tagMenu.value.tag = ''
}

function openTagRename() {
  tagRenameTarget.value = tagMenu.value.tag
  tagRenameValue.value = tagMenu.value.tag
  closeTagMenu()
}

async function confirmTagRename() {
  const oldName = tagRenameTarget.value
  const newName = tagRenameValue.value.trim()
  tagRenameTarget.value = null
  if (!oldName || !newName || oldName === newName) return
  await store.renameTag(oldName, newName)
}

function openTagDelete() {
  tagDeleteTarget.value = tagMenu.value.tag
  closeTagMenu()
}

async function confirmTagDelete() {
  const tag = tagDeleteTarget.value
  tagDeleteTarget.value = null
  if (!tag) return
  await store.removeTag(tag)
}

// ── 单个文档的标签 ──────────────────────────────────────────────────────────

function openTagDialog(doc: SessionInfo) {
  tagDialog.value = { visible: true, document: doc }
  newTag.value = ''
  closeContextMenu()
}

function closeTagDialog() {
  tagDialog.value = { visible: false, document: null }
  newTag.value = ''
}

async function addTag() {
  const doc = tagDialog.value.document
  const tag = newTag.value.trim()
  if (!doc || !tag) return
  newTag.value = ''
  await store.setDocumentTags(doc.id, [...getDocumentTags(doc.id), tag])
}

async function removeTag(tag: string) {
  const doc = tagDialog.value.document
  if (!doc) return
  await store.setDocumentTags(doc.id, getDocumentTags(doc.id).filter(t => t !== tag))
}

async function addSuggestedTag(tag: string) {
  const doc = tagDialog.value.document
  if (!doc) return
  await store.setDocumentTags(doc.id, [...getDocumentTags(doc.id), tag])
}

function suggestedTags(documentId: string): string[] {
  const own = getDocumentTags(documentId)
  return store.allTagNames.filter(t => !own.includes(t))
}

// ── 右键菜单 / 重命名 / 删除 ────────────────────────────────────────────────

function showContextMenu(event: MouseEvent, doc: SessionInfo) {
  event.preventDefault()
  event.stopPropagation()
  contextMenu.value = { visible: true, x: event.clientX, y: event.clientY, document: doc }
}

function closeContextMenu() {
  contextMenu.value.visible = false
  contextMenu.value.document = null
}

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
    store.forgetDocument(doc.id)
    store.refreshTree().catch(() => {})
    emit('deleted', doc.id)
  } catch (e) {
    console.error('Delete failed:', e)
  } finally {
    deletingId.value = null
  }
}

// Click outside to close menus
function handleClickOutside(event: MouseEvent) {
  const target = event.target as HTMLElement
  if (!target.closest('.context-menu') && !target.closest('.tag-dialog')) {
    closeContextMenu()
  }
  if (!target.closest('.tag-menu')) closeTagMenu()
}

onMounted(() => {
  document.addEventListener('click', handleClickOutside)
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
  resetDrag()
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
        <span v-if="store.selectedTags.length" class="badge">{{ store.selectedTags.length }}</span>
      </button>

      <div class="view-switch">
        <button
          class="view-btn"
          :class="{ active: viewMode === 'folder' }"
          title="文件夹视图"
          @click="setViewMode('folder')"
        >
          <span class="material-symbols-outlined">folder</span>
        </button>
        <button
          class="view-btn"
          :class="{ active: viewMode === 'time' }"
          title="时间视图"
          @click="setViewMode('time')"
        >
          <span class="material-symbols-outlined">schedule</span>
        </button>
      </div>
    </div>

    <!-- Tag Filter Panel -->
    <div v-if="showTagFilter" class="tag-filter-panel">
      <div v-if="allTags.length" class="tag-chips">
        <button
          v-for="tag in allTags"
          :key="tag.name"
          class="tag-chip"
          :class="{ selected: store.selectedTags.includes(tag.name) }"
          :title="`右键管理标签「${tag.name}」`"
          @click="toggleTagFilter(tag.name)"
          @contextmenu="showTagMenu($event, tag.name)"
        >
          {{ tag.name }}
          <span class="chip-count">{{ tag.count }}</span>
        </button>
      </div>
      <span v-else class="tag-empty">暂无标签，右键文档 → 管理标签</span>
      <button v-if="store.selectedTags.length" class="clear-tags-btn" @click="clearTagFilter">
        清除
      </button>
    </div>

    <!-- Folder Tree（含 全部/未分类/已归档 入口 + "文件夹"折叠区） -->
    <div class="tree-section">
      <FolderTree />
    </div>

    <!-- 当前位置 -->
    <div class="scope-bar">
      <span class="material-symbols-outlined">filter_list</span>
      <span class="scope-text">{{ scopeLabel }}</span>
      <label v-if="store.scope === 'folder'" class="sub-toggle" title="是否包含子文件夹里的文档">
        <input v-model="store.includeSubfolders" type="checkbox" />
        含子文件夹
      </label>
      <span class="scope-total">{{ filteredDocuments.length }}</span>
    </div>

    <!-- Documents Container -->
    <div class="documents-container">
      <!-- Empty State -->
      <div v-if="filteredDocuments.length === 0" class="empty-state">
        <span class="material-symbols-outlined">{{ searchQuery ? 'search_off' : 'folder_off' }}</span>
        <p>{{ searchQuery ? '未找到匹配的文档' : '这里还没有文档' }}</p>
        <p class="hint">{{ searchQuery ? '尝试其他搜索词' : '把文档拖到文件夹即可归类' }}</p>
      </div>

      <!-- 文件夹视图：单列 -->
      <template v-else-if="viewMode === 'folder'">
        <DocumentCard
          v-for="doc in sortedDocuments"
          :key="doc.id"
          :document="doc"
          :is-active="doc.id === currentDocumentId"
          :is-pinned="isPinned(doc.id)"
          :is-archived="isArchived(doc.id)"
          :is-renaming="renamingId === doc.id"
          :is-deleting="deletingId === doc.id"
          :rename-value="renameValue"
          :tags="getDocumentTags(doc.id)"
          :folder-name="store.scope === 'folder' ? '' : folderNameOf(doc.id)"
          @click="emit('select', doc)"
          @dblclick="startRename(doc)"
          @contextmenu="showContextMenu($event, doc)"
          @delete="showDeleteDialog(doc)"
          @dragstart="onCardDragStart($event, doc)"
          @dragend="resetDrag()"
          @update:rename-value="renameValue = $event"
          @finish-rename="finishRename"
          @cancel-rename="cancelRename"
        />
      </template>

      <!-- 时间视图：按创建时间分组 -->
      <template v-else>
        <div
          v-for="group in [
            { key: 'pinned', label: '置顶', icon: 'push_pin', docs: groupedDocuments.pinned },
            { key: 'today', label: '今天', icon: '', docs: groupedDocuments.today },
            { key: 'thisWeek', label: '本周', icon: '', docs: groupedDocuments.thisWeek },
            { key: 'earlier', label: '更早', icon: '', docs: groupedDocuments.earlier },
            { key: 'archived', label: '已归档', icon: 'archive', docs: groupedDocuments.archived },
          ].filter(g => g.docs.length)"
          :key="group.key"
          class="document-group"
          :class="{ 'archived-group': group.key === 'archived' }"
        >
          <div class="group-header">
            <span v-if="group.icon" class="material-symbols-outlined">{{ group.icon }}</span>
            {{ group.label }}
          </div>
          <DocumentCard
            v-for="doc in group.docs"
            :key="doc.id"
            :document="doc"
            :is-active="doc.id === currentDocumentId"
            :is-pinned="isPinned(doc.id)"
            :is-archived="isArchived(doc.id)"
            :is-renaming="renamingId === doc.id"
            :is-deleting="deletingId === doc.id"
            :rename-value="renameValue"
            :tags="getDocumentTags(doc.id)"
            :folder-name="folderNameOf(doc.id)"
            @click="emit('select', doc)"
            @dblclick="startRename(doc)"
            @contextmenu="showContextMenu($event, doc)"
            @delete="showDeleteDialog(doc)"
            @dragstart="onCardDragStart($event, doc)"
            @dragend="resetDrag()"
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
          <button
            v-if="store.getMeta(contextMenu.document!.id).folder_id"
            class="menu-item"
            @click="removeFromFolder(contextMenu.document!)"
          >
            <span class="material-symbols-outlined">folder_off</span>
            移出文件夹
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

    <!-- Tag Context Menu（全局标签管理） -->
    <Teleport to="body">
      <div
        v-if="tagMenu.visible"
        class="context-menu tag-menu"
        :style="{ left: tagMenu.x + 'px', top: tagMenu.y + 'px' }"
      >
        <button class="menu-item" @click="openTagRename">
          <span class="material-symbols-outlined">edit</span>
          重命名标签
        </button>
        <button class="menu-item danger" @click="openTagDelete">
          <span class="material-symbols-outlined">delete</span>
          删除标签
        </button>
      </div>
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
              <div v-if="suggestedTags(tagDialog.document?.id || '').length > 0" class="suggested-tags">
                <span class="suggested-label">已有标签：</span>
                <button
                  v-for="tag in suggestedTags(tagDialog.document?.id || '')"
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

    <!-- 标签重命名 -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="tagRenameTarget" class="dialog-overlay" @click.self="tagRenameTarget = null">
          <div class="tag-dialog">
            <div class="dialog-header">
              <h3>重命名标签</h3>
              <button class="close-dialog-btn" @click="tagRenameTarget = null">
                <span class="material-symbols-outlined">close</span>
              </button>
            </div>
            <div class="dialog-body">
              <p class="dialog-message">
                「{{ tagRenameTarget }}」将在所有文档上被替换。
              </p>
              <div class="add-tag-row">
                <input
                  v-model="tagRenameValue"
                  type="text"
                  placeholder="新标签名"
                  @keydown.enter="confirmTagRename"
                />
              </div>
              <div class="dialog-actions">
                <button class="btn-cancel" @click="tagRenameTarget = null">取消</button>
                <button class="btn-primary" :disabled="!tagRenameValue.trim()" @click="confirmTagRename">
                  确定
                </button>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>

    <!-- 标签删除确认 -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="tagDeleteTarget" class="dialog-overlay" @click.self="tagDeleteTarget = null">
          <div class="delete-dialog">
            <div class="dialog-icon">
              <span class="material-symbols-outlined">label_off</span>
            </div>
            <h3 class="dialog-title">删除标签</h3>
            <p class="dialog-message">
              将从所有文档上移除标签 <strong>"{{ tagDeleteTarget }}"</strong>，文档本身不受影响。
            </p>
            <div class="dialog-actions">
              <button class="btn-cancel" @click="tagDeleteTarget = null">取消</button>
              <button class="btn-delete" @click="confirmTagDelete">删除</button>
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
  align-items: center;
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

/* 视图切换 */
.view-switch {
  display: flex;
  margin-left: auto;
  border: 1px solid var(--border-color, rgba(255, 255, 255, 0.1));
  border-radius: 6px;
  overflow: hidden;
}

.view-btn {
  width: 26px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  transition: all 0.15s ease;
}

.view-btn:hover {
  color: var(--c-primary, #00f2ff);
}

.view-btn.active {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  color: var(--c-primary, #00f2ff);
}

.view-btn .material-symbols-outlined {
  font-size: 15px;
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

.tag-empty {
  flex: 1;
  font-size: 0.7rem;
  color: var(--c-text-muted, #6b7280);
}

.tag-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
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

.chip-count {
  opacity: 0.6;
  font-size: 0.62rem;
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

/* Folder Tree Section */
.tree-section {
  flex-shrink: 0;
  max-height: 42%;
  overflow-y: auto;
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

/* 当前位置 */
.scope-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  font-size: 0.72rem;
  color: var(--c-text-muted, #6b7280);
  border-bottom: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.scope-bar .material-symbols-outlined {
  font-size: 14px;
}

.scope-text {
  color: var(--c-text-main, #e6e6e6);
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sub-toggle {
  display: flex;
  align-items: center;
  gap: 3px;
  cursor: pointer;
}

.sub-toggle input {
  width: 12px;
  height: 12px;
  accent-color: var(--c-primary, #00f2ff);
  cursor: pointer;
}

.scope-total {
  margin-left: auto;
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
.btn-delete,
.btn-primary {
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

.btn-primary {
  background: var(--c-primary, #00f2ff);
  color: var(--bg-main, #0a0e14);
}

.btn-primary:disabled {
  opacity: 0.4;
  cursor: not-allowed;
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
