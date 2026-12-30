<script setup lang="ts">
/**
 * ThreadList - 对话线程列表组件
 *
 * 在 ChatPanel 中显示当前 PDF 文档的所有对话线程
 * 支持：新建、切换、重命名、删除线程
 */
import { ref, computed, watch, onMounted } from 'vue'
import type { ThreadInfo } from '@/api/pdfChat'
import { getThreads, createThread, deleteThread, renameThread } from '@/api/pdfChat'

const props = defineProps<{
  sessionId: string
  currentThreadId?: string | null
}>()

const emit = defineEmits<{
  'select': [thread: ThreadInfo]
  'thread-created': [thread: ThreadInfo]
}>()

// Data
const threads = ref<ThreadInfo[]>([])
const loading = ref(false)
const creating = ref(false)
const error = ref<string | null>(null)

// Rename state
const renamingId = ref<string | null>(null)
const renameValue = ref('')

// Delete confirm state
const deletingId = ref<string | null>(null)

// Computed
const sortedThreads = computed(() => {
  // Sort by updated_at desc, then created_at desc
  return [...threads.value].sort((a, b) => {
    const aTime = a.updated_at || a.created_at
    const bTime = b.updated_at || b.created_at
    return new Date(bTime).getTime() - new Date(aTime).getTime()
  })
})

// Load threads
async function loadThreads() {
  if (!props.sessionId) return

  loading.value = true
  error.value = null

  try {
    const result = await getThreads(props.sessionId)
    threads.value = result.threads
  } catch (e) {
    error.value = '加载对话列表失败'
    console.error('Failed to load threads:', e)
  } finally {
    loading.value = false
  }
}

/** 后端首轮自动命名后就地更新标题（由 ChatPanel 在 thread_updated 事件时调用） */
function applyRename(threadId: string, title: string) {
  const t = threads.value.find(x => x.id === threadId)
  if (t) t.title = title
}

defineExpose({ applyRename, reload: loadThreads })

// Create new thread
async function handleCreateThread() {
  if (!props.sessionId || creating.value) return

  creating.value = true
  try {
    const result = await createThread(props.sessionId)
    threads.value.unshift(result.thread)
    emit('thread-created', result.thread)
    emit('select', result.thread)
  } catch (e) {
    error.value = '创建对话失败'
    console.error('Failed to create thread:', e)
  } finally {
    creating.value = false
  }
}

// Start rename
function startRename(thread: ThreadInfo) {
  renamingId.value = thread.id
  renameValue.value = thread.title || ''
}

// Finish rename
async function finishRename() {
  if (!renamingId.value || !renameValue.value.trim()) {
    renamingId.value = null
    return
  }

  const threadId = renamingId.value
  const newTitle = renameValue.value.trim()
  renamingId.value = null

  try {
    await renameThread(threadId, newTitle)
    const thread = threads.value.find(t => t.id === threadId)
    if (thread) {
      thread.title = newTitle
    }
  } catch (e) {
    console.error('Failed to rename thread:', e)
  }
}

// Cancel rename
function cancelRename() {
  renamingId.value = null
}

// Handle rename keydown
function handleRenameKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter') finishRename()
  if (e.key === 'Escape') cancelRename()
}

// Confirm delete
async function confirmDelete() {
  if (!deletingId.value) return

  const threadId = deletingId.value
  deletingId.value = null

  try {
    await deleteThread(threadId)
    threads.value = threads.value.filter(t => t.id !== threadId)

    // If deleted current thread, select first available
    if (props.currentThreadId === threadId && threads.value.length > 0) {
      emit('select', threads.value[0])
    }
  } catch (e) {
    console.error('Failed to delete thread:', e)
  }
}

// Format time
function formatTime(dateStr?: string): string {
  if (!dateStr) return ''
  const date = new Date(dateStr)
  const now = new Date()
  const diff = now.getTime() - date.getTime()

  if (diff < 60000) return '刚刚'
  if (diff < 3600000) return `${Math.floor(diff / 60000)}分钟前`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)}小时前`
  if (diff < 604800000) return `${Math.floor(diff / 86400000)}天前`
  return date.toLocaleDateString('zh-CN')
}

// Watch for session changes
watch(() => props.sessionId, () => {
  loadThreads()
}, { immediate: true })

onMounted(() => {
  loadThreads()
})
</script>

<template>
  <div class="thread-list">
    <!-- Header -->
    <div class="thread-header">
      <span class="header-title">对话历史</span>
      <button
        class="new-thread-btn"
        :disabled="creating"
        title="新建对话"
        @click="handleCreateThread"
      >
        <span v-if="creating" class="material-symbols-outlined spinning">sync</span>
        <span v-else class="material-symbols-outlined">add</span>
      </button>
    </div>

    <!-- Error -->
    <div v-if="error" class="error-message">
      <span class="material-symbols-outlined">error</span>
      {{ error }}
    </div>

    <!-- Loading -->
    <div v-else-if="loading" class="loading">
      <span class="material-symbols-outlined spinning">sync</span>
      <span>加载中...</span>
    </div>

    <!-- Empty state -->
    <div v-else-if="threads.length === 0" class="empty-state">
      <span class="material-symbols-outlined">forum</span>
      <p>暂无对话</p>
      <button class="create-btn" @click="handleCreateThread">
        <span class="material-symbols-outlined">add</span>
        开始新对话
      </button>
    </div>

    <!-- Thread list -->
    <div v-else class="thread-items">
      <div
        v-for="thread in sortedThreads"
        :key="thread.id"
        class="thread-item"
        :class="{ active: thread.id === currentThreadId }"
        @click="emit('select', thread)"
      >
        <!-- Rename input -->
        <input
          v-if="renamingId === thread.id"
          v-model="renameValue"
          class="rename-input"
          type="text"
          @blur="finishRename"
          @keydown="handleRenameKeydown"
          @click.stop
        />
        <!-- Thread info -->
        <template v-else>
          <div class="thread-info">
            <span class="thread-title">{{ thread.title || '新对话' }}</span>
            <span class="thread-meta">
              {{ thread.message_count }} 条 · {{ formatTime(thread.updated_at || thread.created_at) }}
            </span>
          </div>
          <div class="thread-actions">
            <button
              class="action-btn"
              title="重命名"
              @click.stop="startRename(thread)"
            >
              <span class="material-symbols-outlined">edit</span>
            </button>
            <button
              class="action-btn delete"
              title="删除"
              @click.stop="deletingId = thread.id"
            >
              <span class="material-symbols-outlined">delete</span>
            </button>
          </div>
        </template>
      </div>
    </div>

    <!-- Delete confirmation dialog -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="deletingId" class="dialog-overlay" @click.self="deletingId = null">
          <div class="delete-dialog">
            <div class="dialog-icon">
              <span class="material-symbols-outlined">delete</span>
            </div>
            <h3 class="dialog-title">删除对话</h3>
            <p class="dialog-message">
              确定要删除这个对话吗？所有消息都将被永久删除。
            </p>
            <div class="dialog-actions">
              <button class="btn-cancel" @click="deletingId = null">取消</button>
              <button class="btn-confirm" @click="confirmDelete">删除</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.thread-list {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* Header */
.thread-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border-bottom: 1px solid var(--c-border);
  flex-shrink: 0;
}

.header-title {
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--c-text-muted);
}

.new-thread-btn {
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border: none;
  border-radius: 6px;
  color: var(--c-primary);
  cursor: pointer;
  transition: all 0.15s ease;
}

.new-thread-btn:hover:not(:disabled) {
  background: var(--c-primary);
  color: var(--bg-main);
}

.new-thread-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.new-thread-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Error */
.error-message {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
  color: var(--c-alert);
  font-size: 0.85rem;
}

.error-message .material-symbols-outlined {
  font-size: 18px;
}

/* Loading */
.loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 20px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.loading .material-symbols-outlined {
  font-size: 18px;
}

/* Empty state */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 30px 20px;
  text-align: center;
  gap: 8px;
}

.empty-state .material-symbols-outlined {
  font-size: 40px;
  opacity: 0.3;
}

.empty-state p {
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.create-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  margin-top: 8px;
  background: var(--c-primary);
  color: var(--bg-main);
  border: none;
  border-radius: 6px;
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.create-btn:hover {
  transform: translateY(-1px);
}

.create-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Thread items */
.thread-items {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.thread-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
  margin-bottom: 4px;
  position: relative;
}

.thread-item:hover {
  background: rgba(255, 255, 255, 0.05);
}

.thread-item.active {
  background: var(--c-primary-dim);
}

.thread-item.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 6px;
  bottom: 6px;
  width: 3px;
  background: var(--c-primary);
  border-radius: 0 3px 3px 0;
}

.thread-info {
  flex: 1;
  min-width: 0;
}

.thread-title {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.thread-meta {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-top: 2px;
}

/* Thread actions */
.thread-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.thread-item:hover .thread-actions {
  opacity: 1;
}

.action-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
}

.action-btn:hover {
  background: rgba(255, 255, 255, 0.1);
  color: var(--c-text-main);
}

.action-btn.delete:hover {
  background: rgba(255, 62, 62, 0.15);
  color: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Rename input */
.rename-input {
  flex: 1;
  padding: 4px 8px;
  background: var(--bg-main);
  border: 1px solid var(--c-primary);
  border-radius: 4px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
}

/* Delete dialog */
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
  width: 300px;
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
  color: var(--c-alert);
}

.dialog-title {
  margin: 0 0 8px;
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.dialog-message {
  margin: 0 0 20px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
  line-height: 1.5;
}

.dialog-actions {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.btn-cancel,
.btn-confirm {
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
  color: var(--c-text-main);
}

.btn-cancel:hover {
  opacity: 0.8;
}

.btn-confirm {
  background: var(--c-alert);
  color: #fff;
}

.btn-confirm:hover {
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

/* Utilities */
.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>

<!-- Global styles for theme handling -->
<style>
[data-theme="light"] .dialog-overlay {
  background: transparent !important;
}
</style>
