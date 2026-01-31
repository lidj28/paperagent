<script setup lang="ts">
/**
 * Message Editor Component
 * Inline editor for editing user messages
 * Inspired by Cherry-Studio MessageEditor
 */
import { ref, onMounted, nextTick } from 'vue'

const props = defineProps<{
  content: string
  messageId: string
}>()

const emit = defineEmits<{
  save: [content: string]
  cancel: []
}>()

const editContent = ref(props.content)
const textareaRef = ref<HTMLTextAreaElement | null>(null)

onMounted(() => {
  nextTick(() => {
    if (textareaRef.value) {
      textareaRef.value.focus()
      // Select all text
      textareaRef.value.select()
      // Auto-resize
      autoResize()
    }
  })
})

function autoResize() {
  if (textareaRef.value) {
    textareaRef.value.style.height = 'auto'
    textareaRef.value.style.height = Math.min(textareaRef.value.scrollHeight, 300) + 'px'
  }
}

function handleKeyDown(e: KeyboardEvent) {
  // Ctrl/Cmd + Enter to save
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault()
    handleSave()
    return
  }
  // Escape to cancel
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('cancel')
  }
}

function handleSave() {
  const trimmed = editContent.value.trim()
  if (trimmed && trimmed !== props.content) {
    emit('save', trimmed)
  } else {
    emit('cancel')
  }
}
</script>

<template>
  <div class="message-editor">
    <textarea
      ref="textareaRef"
      v-model="editContent"
      class="editor-input"
      placeholder="Edit message..."
      @keydown="handleKeyDown"
      @input="autoResize"
    />
    <div class="editor-footer">
      <span class="shortcut-hint">
        <kbd>Ctrl</kbd>+<kbd>Enter</kbd> save &middot; <kbd>Esc</kbd> cancel
      </span>
      <div class="editor-actions">
        <button class="editor-btn cancel" @click="emit('cancel')">Cancel</button>
        <button
          class="editor-btn save"
          :disabled="!editContent.trim() || editContent.trim() === content"
          @click="handleSave"
        >
          Save & Resend
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.message-editor {
  background: var(--bg-card);
  border: 1px solid var(--c-primary);
  border-radius: 10px;
  overflow: hidden;
}

.editor-input {
  width: 100%;
  min-height: 60px;
  max-height: 300px;
  padding: 12px 14px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.9rem;
  font-family: inherit;
  line-height: 1.6;
  resize: none;
  outline: none;
}

.editor-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-main);
}

.shortcut-hint {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.shortcut-hint kbd {
  display: inline-block;
  padding: 1px 4px;
  font-size: 0.7rem;
  font-family: inherit;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 3px;
}

.editor-actions {
  display: flex;
  gap: 8px;
}

.editor-btn {
  padding: 6px 14px;
  font-size: 0.8rem;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.editor-btn.cancel {
  background: transparent;
  color: var(--c-text-muted);
}

.editor-btn.cancel:hover {
  background: var(--c-border);
  color: var(--c-text-main);
}

.editor-btn.save {
  background: var(--c-primary);
  color: white;
}

.editor-btn.save:hover:not(:disabled) {
  filter: brightness(1.1);
}

.editor-btn.save:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
</style>
