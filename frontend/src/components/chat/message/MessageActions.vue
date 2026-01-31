<script setup lang="ts">
/**
 * Message Actions Component
 * Enhanced message operations with feedback animations
 * Inspired by Cherry-Studio MessageMenubar
 */
import { ref, computed } from 'vue'
import type { Message } from '@/types/message'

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
  regenerate: []
}>()

// Copy state with feedback
const copied = ref(false)
const copiedMarkdown = ref(false)
const showDeleteConfirm = ref(false)

// Computed
const isAssistant = computed(() => props.message.role === 'assistant')
const canEdit = computed(() => props.message.role === 'user' && !props.isStreaming)
const showRegenerate = computed(() =>
  isAssistant.value && props.isLast && props.canRegenerate && !props.isStreaming
)

// Actions
async function handleCopy() {
  try {
    await navigator.clipboard.writeText(props.message.content || '')
    copied.value = true
    emit('copy', props.message.content || '')
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

async function handleCopyMarkdown() {
  try {
    // For assistant messages, copy with markdown formatting
    const content = props.message.content || ''
    await navigator.clipboard.writeText(content)
    copiedMarkdown.value = true
    emit('copyMarkdown', content)
    setTimeout(() => { copiedMarkdown.value = false }, 2000)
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
  emit('regenerate')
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
        {{ copiedMarkdown ? 'check' : 'code' }}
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

    <!-- Regenerate (for last assistant message) -->
    <button
      v-if="showRegenerate"
      class="action-btn"
      title="Regenerate"
      @click="handleRegenerate"
    >
      <span class="material-symbols-outlined">refresh</span>
    </button>

    <!-- Delete -->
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

/* Delete confirmation popup */
.delete-confirm {
  position: absolute;
  top: 100%;
  right: 0;
  margin-top: 4px;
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
