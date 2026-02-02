<script setup lang="ts">
/**
 * Block Actions Component
 * Provides common actions for message blocks (copy, regenerate, etc.)
 */
import { ref, computed } from 'vue'
import type { MessageBlock } from '@/types/message'
import { MessageBlockType } from '@/types/message'

const props = defineProps<{
  block: MessageBlock
  /** Show actions on hover only */
  showOnHover?: boolean
  /** Position of actions */
  position?: 'top-right' | 'bottom-right' | 'inline'
}>()

const emit = defineEmits<{
  copy: []
  regenerate: []
  edit: []
  delete: []
  expand: []
  collapse: []
}>()

const copied = ref(false)
const isHovering = ref(false)

// Get copyable content from block
const copyableContent = computed(() => {
  switch (props.block.type) {
    case MessageBlockType.TEXT:
      return (props.block as any).content
    case MessageBlockType.CODE:
      return (props.block as any).content
    case MessageBlockType.THINKING:
      return (props.block as any).content
    case MessageBlockType.TOOL_RESULT:
      const result = (props.block as any).content
      return typeof result === 'string' ? result : JSON.stringify(result, null, 2)
    case MessageBlockType.ERROR:
      return (props.block as any).content
    default:
      return ''
  }
})

// Check if block supports copy
const canCopy = computed(() => {
  return [
    MessageBlockType.TEXT,
    MessageBlockType.CODE,
    MessageBlockType.THINKING,
    MessageBlockType.TOOL_RESULT,
    MessageBlockType.ERROR,
  ].includes(props.block.type)
})

// Check if block supports regenerate
const canRegenerate = computed(() => {
  return [
    MessageBlockType.TEXT,
    MessageBlockType.CODE,
  ].includes(props.block.type)
})

// Check if block supports edit
const canEdit = computed(() => {
  return props.block.type === MessageBlockType.CODE
})

// Copy content to clipboard
async function handleCopy() {
  if (!copyableContent.value) return

  try {
    await navigator.clipboard.writeText(copyableContent.value)
    copied.value = true
    emit('copy')
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Handle regenerate
function handleRegenerate() {
  emit('regenerate')
}

// Handle edit
function handleEdit() {
  emit('edit')
}

// Handle delete
function handleDelete() {
  emit('delete')
}
</script>

<template>
  <div
    class="block-actions"
    :class="[
      position || 'top-right',
      { 'show-on-hover': showOnHover, visible: isHovering || !showOnHover }
    ]"
    @mouseenter="isHovering = true"
    @mouseleave="isHovering = false"
  >
    <!-- Copy -->
    <button
      v-if="canCopy"
      class="action-btn"
      :class="{ success: copied }"
      @click="handleCopy"
      :title="copied ? 'Copied!' : 'Copy'"
    >
      <span class="material-symbols-outlined">
        {{ copied ? 'check' : 'content_copy' }}
      </span>
    </button>

    <!-- Edit (for code blocks) -->
    <button
      v-if="canEdit"
      class="action-btn"
      @click="handleEdit"
      title="Edit"
    >
      <span class="material-symbols-outlined">edit</span>
    </button>

    <!-- Regenerate -->
    <button
      v-if="canRegenerate"
      class="action-btn"
      @click="handleRegenerate"
      title="Regenerate"
    >
      <span class="material-symbols-outlined">refresh</span>
    </button>

    <!-- Delete -->
    <button
      class="action-btn danger"
      @click="handleDelete"
      title="Delete"
    >
      <span class="material-symbols-outlined">delete</span>
    </button>
  </div>
</template>

<style scoped>
.block-actions {
  display: flex;
  gap: 2px;
  padding: 4px;
  background: var(--bg-card);
  border: var(--border-base);
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  transition: opacity 0.2s ease, transform 0.2s ease;
}

/* Position variants */
.block-actions.top-right {
  position: absolute;
  top: 8px;
  right: 8px;
}

.block-actions.bottom-right {
  position: absolute;
  bottom: 8px;
  right: 8px;
}

.block-actions.inline {
  position: relative;
  display: inline-flex;
}

/* Show on hover behavior */
.block-actions.show-on-hover {
  opacity: 0;
  transform: translateY(-4px);
  pointer-events: none;
}

.block-actions.show-on-hover.visible {
  opacity: 1;
  transform: translateY(0);
  pointer-events: auto;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.15s ease;
  border-radius: 4px;
}

.action-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn.success {
  color: var(--c-success);
}

.action-btn.danger:hover {
  color: var(--c-alert);
  background: rgba(255, 62, 62, 0.1);
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Light theme */
[data-theme="light"] .block-actions {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
}
</style>
