<script setup lang="ts">
/**
 * SelectionToolbar - Floating toolbar for PDF quick actions
 *
 * Provides quick-action buttons for interacting with the PDF content:
 * - Send selected text to chat
 * - Ask AI about specific topics
 * - Quick prompts for the current document
 */

const emit = defineEmits<{
  action: [type: string, prompt?: string]
}>()

const quickActions = [
  { id: 'summarize', icon: 'summarize', label: 'Summarize', prompt: 'Summarize this document concisely.' },
  { id: 'key-findings', icon: 'lightbulb', label: 'Key Findings', prompt: 'What are the key findings of this paper?' },
  { id: 'methodology', icon: 'science', label: 'Methodology', prompt: 'Explain the methodology used in this paper.' },
  { id: 'limitations', icon: 'warning', label: 'Limitations', prompt: 'What are the limitations mentioned in this paper?' },
  { id: 'contributions', icon: 'stars', label: 'Contributions', prompt: 'What are the main contributions of this paper?' },
  { id: 'references', icon: 'menu_book', label: 'Related Work', prompt: 'Summarize the related work discussed in this paper.' },
]
</script>

<template>
  <div class="selection-toolbar">
    <div class="toolbar-header">
      <span class="material-symbols-outlined">auto_fix_high</span>
      <span>Quick Actions</span>
    </div>
    <div class="toolbar-actions">
      <button
        v-for="action in quickActions"
        :key="action.id"
        class="toolbar-btn"
        :title="action.label"
        @click="emit('action', action.id, action.prompt)"
      >
        <span class="material-symbols-outlined">{{ action.icon }}</span>
        <span class="btn-label">{{ action.label }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.selection-toolbar {
  position: absolute;
  bottom: 40px;
  right: 12px;
  background: var(--bg-dropdown, #1a1f2e);
  border: var(--border-accent);
  border-radius: 10px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
  z-index: 50;
  overflow: hidden;
  min-width: 180px;
}

.toolbar-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  border-bottom: var(--border-base);
}

.toolbar-header .material-symbols-outlined {
  font-size: 14px;
  color: var(--c-primary);
}

.toolbar-actions {
  padding: 4px;
  display: flex;
  flex-direction: column;
}

.toolbar-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.8rem;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.12s ease;
  text-align: left;
}

.toolbar-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.toolbar-btn .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
  transition: color 0.12s ease;
}

.toolbar-btn:hover .material-symbols-outlined {
  color: var(--c-primary);
}

.btn-label {
  flex: 1;
}
</style>
