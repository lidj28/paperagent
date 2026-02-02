<script setup lang="ts">
/**
 * Knowledge Base Button Component
 * Toggle and selector for knowledge base in chat
 */
import { ref, computed } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'

const props = defineProps<{
  enabled?: boolean
  selectedBases?: string[]
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:enabled': [value: boolean]
  'update:selectedBases': [value: string[]]
}>()

const knowledgeStore = useKnowledgeStore()
const showPanel = ref(false)

// Get available knowledge bases
const knowledgeBases = computed(() => knowledgeStore.allBases)

// Selected count for display
const selectedCount = computed(() => props.selectedBases?.length || 0)

function toggle() {
  if (props.disabled) return
  emit('update:enabled', !props.enabled)
}

function togglePanel(e: Event) {
  e.stopPropagation()
  showPanel.value = !showPanel.value
}

function selectBase(baseId: string) {
  const current = props.selectedBases || []
  const index = current.indexOf(baseId)
  if (index === -1) {
    emit('update:selectedBases', [...current, baseId])
  } else {
    emit('update:selectedBases', current.filter(id => id !== baseId))
  }
}

function isSelected(baseId: string): boolean {
  return props.selectedBases?.includes(baseId) || false
}

// Close panel when clicking outside
function handleClickOutside(e: Event) {
  const target = e.target as HTMLElement
  if (!target.closest('.knowledge-button-wrapper')) {
    showPanel.value = false
  }
}

// Add/remove click listener
import { onMounted, onUnmounted } from 'vue'
onMounted(() => {
  document.addEventListener('click', handleClickOutside)
})
onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
})
</script>

<template>
  <div class="knowledge-button-wrapper">
    <button
      class="tool-button"
      :class="{ active: enabled, disabled }"
      :disabled="disabled"
      @click="toggle"
    >
      <span class="material-symbols-outlined icon">menu_book</span>
      <span class="label">知识库</span>
      <span v-if="selectedCount > 0" class="count-badge">{{ selectedCount }}</span>
      <button
        v-if="enabled"
        class="dropdown-btn"
        @click="togglePanel"
      >
        <span class="material-symbols-outlined">{{ showPanel ? 'expand_less' : 'expand_more' }}</span>
      </button>
    </button>

    <!-- Knowledge Base Selection Panel -->
    <div v-if="showPanel && enabled" class="selection-panel">
      <div class="panel-header">
        <span>选择知识库</span>
        <button class="close-btn" @click="showPanel = false">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>

      <div v-if="knowledgeBases.length === 0" class="empty-state">
        <span class="material-symbols-outlined">folder_off</span>
        <span>暂无知识库</span>
      </div>

      <div v-else class="base-list">
        <label
          v-for="base in knowledgeBases"
          :key="base.id"
          class="base-item"
          :class="{ selected: isSelected(base.id) }"
        >
          <input
            type="checkbox"
            :checked="isSelected(base.id)"
            @change="selectBase(base.id)"
          />
          <span class="material-symbols-outlined base-icon">folder</span>
          <div class="base-info">
            <span class="base-name">{{ base.name }}</span>
            <span class="base-count">{{ base.documentCount || 0 }} 文档</span>
          </div>
        </label>
      </div>
    </div>
  </div>
</template>

<style scoped>
.knowledge-button-wrapper {
  position: relative;
}

.tool-button {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}

.tool-button:hover:not(.disabled) {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.tool-button.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.tool-button.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.icon {
  font-size: 16px;
}

.label {
  font-weight: 500;
}

.count-badge {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  background: var(--c-primary);
  color: var(--bg-main);
  border-radius: 9px;
  font-size: 0.7rem;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
}

.dropdown-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  background: transparent;
  border: none;
  color: inherit;
  cursor: pointer;
  padding: 0;
  margin-left: 2px;
}

.dropdown-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Selection Panel */
.selection-panel {
  position: absolute;
  bottom: 100%;
  left: 0;
  width: 280px;
  max-height: 300px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 8px;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 100;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.close-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
}

.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.close-btn .material-symbols-outlined {
  font-size: 18px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 24px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.empty-state .material-symbols-outlined {
  font-size: 32px;
  opacity: 0.5;
}

.base-list {
  max-height: 240px;
  overflow-y: auto;
  padding: 8px;
}

.base-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.2s ease;
}

.base-item:hover {
  background: var(--bg-main);
}

.base-item.selected {
  background: var(--c-primary-dim);
}

.base-item input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--c-primary);
}

.base-icon {
  font-size: 20px;
  color: var(--c-primary);
}

.base-info {
  flex: 1;
  min-width: 0;
}

.base-name {
  display: block;
  font-size: 0.85rem;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.base-count {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}
</style>
