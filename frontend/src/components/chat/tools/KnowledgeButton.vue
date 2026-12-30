<script setup lang="ts">
/**
 * Knowledge Base Button Component
 * Compact icon toggle with dropdown for knowledge base selection
 */
import { ref, computed, inject, watch, nextTick, onBeforeUnmount } from 'vue'
import type { Ref } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'

const MENU_ID = 'knowledge'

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

// Inject shared menu state
const activeMenu = inject<Ref<string | null>>('activeMenu', ref(null))
const setActiveMenu = inject<(id: string | null) => void>('setActiveMenu', () => {})

const showPanel = computed({
  get: () => activeMenu.value === MENU_ID,
  set: (val: boolean) => setActiveMenu(val ? MENU_ID : null)
})

const knowledgeBases = computed(() => knowledgeStore.allBases)
const selectedCount = computed(() => props.selectedBases?.length || 0)

// --- Teleport positioning ---
const btnRef = ref<HTMLElement | null>(null)
const panelStyle = ref<Record<string, string>>({})

function updatePanelPosition() {
  if (!btnRef.value) return
  const rect = btnRef.value.getBoundingClientRect()
  const panelWidth = 260
  let left = rect.left + rect.width / 2 - panelWidth / 2
  // Clamp to viewport
  if (left < 8) left = 8
  if (left + panelWidth > window.innerWidth - 8) left = window.innerWidth - 8 - panelWidth
  panelStyle.value = {
    position: 'fixed',
    bottom: `${window.innerHeight - rect.top + 8}px`,
    left: `${left}px`,
    width: `${panelWidth}px`,
  }
}

watch(showPanel, async (val) => {
  if (val) {
    await nextTick()
    updatePanelPosition()
  }
})

// Close panel on outside click
function onDocumentClick(e: MouseEvent) {
  if (!showPanel.value) return
  const target = e.target as HTMLElement
  if (btnRef.value?.contains(target)) return
  // Check if click is inside the teleported panel
  const panel = document.querySelector('.kb-selection-panel-teleported')
  if (panel?.contains(target)) return
  showPanel.value = false
}

document.addEventListener('click', onDocumentClick)
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
})

function togglePanel() {
  if (props.disabled) return
  showPanel.value = !showPanel.value
  // Enable when opening panel
  if (showPanel.value && !props.enabled) {
    emit('update:enabled', true)
  }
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
</script>

<template>
  <div ref="btnRef" class="knowledge-btn-wrapper">
    <button
      class="tool-btn"
      :class="{ active: enabled }"
      :disabled="disabled"
      :title="enabled ? `知识库 (${selectedCount} 已选)` : '开启知识库'"
      @click.stop="togglePanel"
    >
      <span class="material-symbols-outlined">menu_book</span>
      <span v-if="selectedCount > 0" class="count-badge">{{ selectedCount }}</span>
    </button>

    <!-- Selection Panel (teleported to body to escape overflow: hidden) -->
    <Teleport to="body">
      <Transition name="fade-slide">
        <div v-if="showPanel" class="selection-panel kb-selection-panel-teleported" :style="panelStyle">
          <div class="panel-header">
            <span class="material-symbols-outlined">menu_book</span>
            <span>选择知识库</span>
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
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.knowledge-btn-wrapper {
  position: relative;
}

.tool-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-secondary);
  cursor: pointer;
  transition: all 0.2s ease;
  position: relative;
}

/* 排除 active：否则 hover 样式会盖住开启态高亮（点击后不即时变色） */
.tool-btn:hover:not(:disabled):not(.active) {
  background: var(--bg-hover);
  color: var(--c-text);
}

.tool-btn.active:hover:not(:disabled) {
  filter: brightness(1.15);
}

.tool-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.tool-btn.active {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}

.tool-btn .material-symbols-outlined {
  font-size: 20px;
}

.count-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
  color: white;
  background: var(--c-primary);
  border-radius: 8px;
}
</style>

<!-- Unscoped styles for teleported panel -->
<style>
.kb-selection-panel-teleported {
  max-height: 300px;
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 10000;
}

.kb-selection-panel-teleported .panel-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-main, #fff);
  background: var(--bg-panel);
}

.kb-selection-panel-teleported .panel-header .material-symbols-outlined {
  font-size: 18px;
}

.kb-selection-panel-teleported .empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 24px;
  color: var(--c-text-muted);
  font-size: 12px;
}

.kb-selection-panel-teleported .empty-state .material-symbols-outlined {
  font-size: 32px;
  opacity: 0.5;
}

.kb-selection-panel-teleported .base-list {
  max-height: 240px;
  overflow-y: auto;
  padding: 6px;
}

.kb-selection-panel-teleported .base-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.kb-selection-panel-teleported .base-item:hover {
  background: var(--bg-panel-hover);
}

.kb-selection-panel-teleported .base-item.selected {
  background: var(--c-primary-soft, var(--c-primary-dim));
}

.kb-selection-panel-teleported .base-item input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--c-primary);
}

.kb-selection-panel-teleported .base-icon {
  font-size: 18px;
  color: var(--c-text-muted);
}

.kb-selection-panel-teleported .base-item.selected .base-icon {
  color: var(--c-primary);
}

.kb-selection-panel-teleported .base-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.kb-selection-panel-teleported .base-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text-main, #fff);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.kb-selection-panel-teleported .base-count {
  font-size: 11px;
  color: var(--c-text-muted);
}

/* Transitions */
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: all 0.2s ease;
}

.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(8px);
}
</style>
