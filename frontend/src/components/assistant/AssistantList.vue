<script setup lang="ts">
import { computed } from 'vue'
import type { Assistant } from '@/types/assistant'

const props = defineProps<{
  assistants: Assistant[]
  activeId: string | null
}>()

const emit = defineEmits<{
  select: [id: string]
  create: []
  edit: [assistant: Assistant]
  delete: [assistant: Assistant]
  setDefault: [assistant: Assistant]
}>()

const builtIn = computed(() => props.assistants.filter(a => a.isBuiltIn))
const custom = computed(() => props.assistants.filter(a => !a.isBuiltIn))
</script>

<template>
  <div class="assistant-list">
    <!-- Built-in Assistants -->
    <div class="list-section" v-if="builtIn.length">
      <div class="section-label">BUILT-IN</div>
      <div
        v-for="a in builtIn" :key="a.id"
        class="assistant-item"
        :class="{ active: a.id === activeId, default: a.isDefault }"
        @click="emit('select', a.id)"
      >
        <span class="assistant-emoji">{{ a.emoji }}</span>
        <div class="assistant-info">
          <span class="assistant-name">{{ a.name }}</span>
          <span v-if="a.isDefault" class="default-badge">DEFAULT</span>
        </div>
        <div class="assistant-actions" @click.stop>
          <button v-if="!a.isDefault" class="icon-btn" title="Set as default" @click="emit('setDefault', a)">
            <span class="material-symbols-outlined">star_outline</span>
          </button>
          <button class="icon-btn" title="Edit" @click="emit('edit', a)">
            <span class="material-symbols-outlined">edit</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Custom Assistants -->
    <div class="list-section">
      <div class="section-label">
        CUSTOM
        <button class="icon-btn add-btn" title="Create assistant" @click="emit('create')">
          <span class="material-symbols-outlined">add</span>
        </button>
      </div>
      <div
        v-for="a in custom" :key="a.id"
        class="assistant-item"
        :class="{ active: a.id === activeId }"
        @click="emit('select', a.id)"
      >
        <span class="assistant-emoji">{{ a.emoji }}</span>
        <div class="assistant-info">
          <span class="assistant-name">{{ a.name }}</span>
          <span v-if="a.description" class="assistant-desc">{{ a.description }}</span>
        </div>
        <div class="assistant-actions" @click.stop>
          <button class="icon-btn" title="Edit" @click="emit('edit', a)">
            <span class="material-symbols-outlined">edit</span>
          </button>
          <button class="icon-btn danger" title="Delete" @click="emit('delete', a)">
            <span class="material-symbols-outlined">delete</span>
          </button>
        </div>
      </div>
      <div v-if="!custom.length" class="empty-hint" @click="emit('create')">
        <span class="material-symbols-outlined">add_circle_outline</span>
        <span>Create your first assistant</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.assistant-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.list-section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.section-label {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
  padding: 4px 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.add-btn {
  opacity: 0.6;
}
.add-btn:hover {
  opacity: 1;
}

.assistant-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
}

.assistant-item:hover {
  background: var(--c-primary-dim);
}

.assistant-item.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
}

.assistant-emoji {
  font-size: 24px;
  flex-shrink: 0;
  width: 32px;
  text-align: center;
}

.assistant-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.assistant-name {
  font-size: 14px;
  font-weight: 500;
  color: var(--c-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.assistant-desc {
  font-size: 11px;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.default-badge {
  font-size: 9px;
  padding: 1px 6px;
  border-radius: 3px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  letter-spacing: 0.05em;
  align-self: flex-start;
}

.assistant-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
}

.assistant-item:hover .assistant-actions {
  opacity: 1;
}

.icon-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  transition: all 0.15s;
}

.icon-btn:hover {
  background: var(--bg-panel);
  color: var(--c-primary);
}

.icon-btn.danger:hover {
  color: var(--c-alert);
}

.icon-btn .material-symbols-outlined {
  font-size: 16px;
}

.empty-hint {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px;
  color: var(--c-text-muted);
  font-size: 13px;
  cursor: pointer;
  border: 1px dashed var(--c-border);
  border-radius: 6px;
  justify-content: center;
  transition: all 0.2s;
}

.empty-hint:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.empty-hint .material-symbols-outlined {
  font-size: 20px;
}
</style>
