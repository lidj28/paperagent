<script setup lang="ts">
/**
 * Message Actions Component
 * Enhanced message operations with feedback animations
 * Inspired by Cherry-Studio MessageMenubar
 *
 * 功能：
 * 1. 复制 (纯文本/Markdown)
 * 2. 导出 (Markdown/HTML/JSON)
 * 3. 重新生成
 * 4. 编辑
 * 5. 删除
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import type { Message } from '@/types/message'
import {
  copyMessageAsMarkdown,
  copyMessageAsPlainText,
  exportMessages,
  downloadExport,
} from '@/services/export'

const props = defineProps<{
  message: Message
  isLast?: boolean
  canRegenerate?: boolean
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  copy: [content: string]
  copyMarkdown: [content: string]
  edit: [messageId: string]
  delete: [messageId: string]
  regenerate: [messageId: string]
  retry: [messageId: string]
  export: [format: string]
}>()

// Copy state with feedback
const copied = ref(false)
const copiedMarkdown = ref(false)
const showDeleteConfirm = ref(false)
const showExportMenu = ref(false)
const deleteContainerRef = ref<HTMLElement | null>(null)
const exportBtnRef = ref<HTMLElement | null>(null)
const exportMenuRef = ref<HTMLElement | null>(null)
/** 导出菜单用 Teleport + fixed 定位，避免被消息列表滚动容器裁切/挤出视口 */
const exportMenuPos = ref({ top: 0, left: 0 })
const EXPORT_MENU_W = 180
const EXPORT_MENU_H = 168

// Computed
const isAssistant = computed(() => props.message.role === 'assistant')
const isUser = computed(() => props.message.role === 'user')
const canEdit = computed(() => props.message.role === 'user' && !props.isStreaming)
const showRegenerate = computed(() =>
  isAssistant.value && props.canRegenerate && !props.isStreaming
)
const showRetry = computed(() =>
  isUser.value && props.canRegenerate && !props.isStreaming
)

// Click outside handler for delete confirmation
function handleClickOutside(event: MouseEvent) {
  const target = event.target as Node
  if (showDeleteConfirm.value && deleteContainerRef.value) {
    if (!deleteContainerRef.value.contains(target)) {
      showDeleteConfirm.value = false
    }
  }
  if (showExportMenu.value) {
    const inBtn = exportBtnRef.value?.contains(target)
    const inMenu = exportMenuRef.value?.contains(target)
    if (!inBtn && !inMenu) showExportMenu.value = false
  }
}

/** 滚动/缩放时关闭，避免 fixed 菜单与按钮脱节 */
function closeExportOnViewportChange() {
  if (showExportMenu.value) showExportMenu.value = false
}

onMounted(() => {
  document.addEventListener('click', handleClickOutside)
  window.addEventListener('scroll', closeExportOnViewportChange, true)
  window.addEventListener('resize', closeExportOnViewportChange)
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
  window.removeEventListener('scroll', closeExportOnViewportChange, true)
  window.removeEventListener('resize', closeExportOnViewportChange)
})

// Actions
async function handleCopy() {
  try {
    const success = await copyMessageAsPlainText(props.message)
    if (success) {
      copied.value = true
      emit('copy', props.message.content || '')
      setTimeout(() => { copied.value = false }, 2000)
    }
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

async function handleCopyMarkdown() {
  try {
    const success = await copyMessageAsMarkdown(props.message)
    if (success) {
      copiedMarkdown.value = true
      emit('copyMarkdown', props.message.content || '')
      setTimeout(() => { copiedMarkdown.value = false }, 2000)
    }
  } catch (err) {
    console.error('Failed to copy markdown:', err)
  }
}

function handleEdit() {
  emit('edit', props.message.id)
}

function handleDelete() {
  showDeleteConfirm.value = true
}

function confirmDelete() {
  emit('delete', props.message.id)
  showDeleteConfirm.value = false
}

function cancelDelete() {
  showDeleteConfirm.value = false
}

function handleRegenerate() {
  emit('regenerate', props.message.id)
}

function handleRetry() {
  emit('retry', props.message.id)
}

function toggleExportMenu() {
  if (showExportMenu.value) {
    showExportMenu.value = false
    return
  }
  const rect = exportBtnRef.value?.getBoundingClientRect()
  if (rect) {
    const margin = 8
    // 右对齐按钮，但夹在视口内
    let left = rect.right - EXPORT_MENU_W
    left = Math.min(left, window.innerWidth - EXPORT_MENU_W - margin)
    left = Math.max(left, margin)
    // 下方放不下就向上翻，最后统一夹进视口
    let top = rect.bottom + 4
    if (top + EXPORT_MENU_H > window.innerHeight - margin) {
      top = rect.top - 4 - EXPORT_MENU_H
    }
    top = Math.min(top, window.innerHeight - EXPORT_MENU_H - margin)
    top = Math.max(top, margin)
    exportMenuPos.value = { top, left }
  }
  showExportMenu.value = true
}

function handleExport(format: 'markdown' | 'markdown_reason' | 'html' | 'json') {
  const result = exportMessages([props.message], { format })
  downloadExport(result)
  emit('export', format)
  showExportMenu.value = false
}
</script>

<template>
  <div class="message-actions">
    <!-- Copy (plain text) -->
    <button
      class="action-btn"
      :class="{ copied }"
      :title="copied ? 'Copied!' : 'Copy'"
      @click="handleCopy"
    >
      <span class="material-symbols-outlined">
        {{ copied ? 'check' : 'content_copy' }}
      </span>
    </button>

    <!-- Copy as Markdown (for assistant) -->
    <button
      v-if="isAssistant"
      class="action-btn"
      :class="{ copied: copiedMarkdown }"
      :title="copiedMarkdown ? 'Copied!' : 'Copy Markdown'"
      @click="handleCopyMarkdown"
    >
      <span class="material-symbols-outlined">
        {{ copiedMarkdown ? 'check' : 'markdown' }}
      </span>
    </button>

    <!-- Edit (for user messages) -->
    <button
      v-if="canEdit"
      class="action-btn"
      title="Edit"
      @click="handleEdit"
    >
      <span class="material-symbols-outlined">edit</span>
    </button>

    <!-- Retry (for user messages - regenerate the following response) -->
    <button
      v-if="showRetry"
      class="action-btn"
      title="Retry"
      @click="handleRetry"
    >
      <span class="material-symbols-outlined">refresh</span>
    </button>

    <!-- Regenerate (for last assistant message) -->
    <button
      v-if="showRegenerate"
      class="action-btn"
      title="Regenerate"
      @click="handleRegenerate"
    >
      <span class="material-symbols-outlined">refresh</span>
    </button>

    <!-- Export Menu -->
    <div class="export-menu-container">
      <button
        ref="exportBtnRef"
        class="action-btn"
        :class="{ active: showExportMenu }"
        title="Export"
        @click="toggleExportMenu"
      >
        <span class="material-symbols-outlined">download</span>
      </button>

      <Teleport to="body">
        <Transition name="menu">
          <div
            v-if="showExportMenu"
            ref="exportMenuRef"
            class="export-menu"
            :style="{ top: `${exportMenuPos.top}px`, left: `${exportMenuPos.left}px` }"
          >
            <button class="menu-item" @click="handleExport('markdown')">
              <span class="material-symbols-outlined">description</span>
              <span>Markdown</span>
            </button>
            <button class="menu-item" @click="handleExport('markdown_reason')">
              <span class="material-symbols-outlined">psychology</span>
              <span>Markdown (含思考)</span>
            </button>
            <button class="menu-item" @click="handleExport('html')">
              <span class="material-symbols-outlined">code</span>
              <span>HTML</span>
            </button>
            <button class="menu-item" @click="handleExport('json')">
              <span class="material-symbols-outlined">data_object</span>
              <span>JSON</span>
            </button>
          </div>
        </Transition>
      </Teleport>
    </div>

    <!-- Delete -->
    <div ref="deleteContainerRef" class="delete-menu-container">
      <button
        class="action-btn delete-btn"
        title="Delete"
        @click="handleDelete"
      >
        <span class="material-symbols-outlined">delete</span>
      </button>

      <!-- Delete Confirmation Popup -->
      <Transition name="fade">
        <div v-if="showDeleteConfirm" class="delete-confirm">
          <span class="confirm-text">Delete this message?</span>
          <div class="confirm-actions">
            <button class="confirm-btn cancel" @click="cancelDelete">Cancel</button>
            <button class="confirm-btn delete" @click="confirmDelete">Delete</button>
          </div>
        </div>
      </Transition>
    </div>
  </div>
</template>

<style scoped>
.message-actions {
  display: flex;
  gap: 4px;
  position: relative;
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
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.action-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.action-btn.copied {
  color: var(--c-success, #52c41a);
}

.action-btn.delete-btn:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Export menu */
.export-menu-container {
  position: relative;
}

/* Delete menu container */
.delete-menu-container {
  position: relative;
}

.export-menu {
  position: fixed;
  min-width: 180px;
  padding: 6px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.2);
  z-index: 3000;
}

.menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.menu-item:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.menu-item .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-text-muted);
}

.menu-item:hover .material-symbols-outlined {
  color: var(--c-primary);
}

/* Delete confirmation popup */
.delete-confirm {
  position: absolute;
  bottom: calc(100% + 4px);
  right: 0;
  padding: 10px 12px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  z-index: 100;
  white-space: nowrap;
}

.confirm-text {
  display: block;
  font-size: 0.85rem;
  color: var(--c-text-main);
  margin-bottom: 10px;
}

.confirm-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

.confirm-btn {
  padding: 5px 12px;
  font-size: 0.8rem;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.confirm-btn.cancel {
  background: var(--bg-main);
  color: var(--c-text-main);
}

.confirm-btn.cancel:hover {
  background: var(--c-border);
}

.confirm-btn.delete {
  background: var(--c-alert);
  color: white;
}

.confirm-btn.delete:hover {
  filter: brightness(1.1);
}

/* Menu transition */
.menu-enter-active,
.menu-leave-active {
  transition: all 0.15s ease;
}

.menu-enter-from,
.menu-leave-to {
  opacity: 0;
  transform: translateY(-4px) scale(0.95);
}

/* Fade transition */
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
