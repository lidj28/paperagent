<script setup lang="ts">
import { computed } from 'vue'
import type { Assistant } from '@/types/assistant'

const props = defineProps<{
  assistants: Assistant[]
  modelValue: string | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string | null]
}>()

const selected = computed(() =>
  props.modelValue ? props.assistants.find(a => a.id === props.modelValue) : null
)
</script>

<template>
  <div class="assistant-selector">
    <select
      class="selector-select"
      :value="modelValue ?? ''"
      @change="emit('update:modelValue', ($event.target as HTMLSelectElement).value || null)"
    >
      <option value="">No assistant</option>
      <option v-for="a in assistants" :key="a.id" :value="a.id">
        {{ a.emoji }} {{ a.name }}
      </option>
    </select>
    <div v-if="selected" class="selector-info">
      <span class="context-badge" :title="`Context: ${selected.settings?.contextCount ?? 5} rounds`">
        <span class="material-symbols-outlined">history</span>
        {{ selected.settings?.contextCount ?? 5 }}
      </span>
      <span v-if="selected.memoryEnabled" class="memory-badge" title="Memory enabled">
        <span class="material-symbols-outlined">psychology</span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.assistant-selector {
  display: flex;
  align-items: center;
  gap: 6px;
}

.selector-select {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  padding: 4px 8px;
  color: var(--c-text);
  font-size: 12px;
  cursor: pointer;
  outline: none;
  max-width: 180px;
}

.selector-select:focus {
  border-color: var(--c-primary);
}

.selector-info {
  display: flex;
  align-items: center;
  gap: 4px;
}

.context-badge,
.memory-badge {
  display: flex;
  align-items: center;
  gap: 2px;
  font-size: 11px;
  color: var(--c-text-muted);
  padding: 2px 6px;
  border-radius: 3px;
  background: var(--c-primary-dim);
}

.context-badge .material-symbols-outlined,
.memory-badge .material-symbols-outlined {
  font-size: 14px;
}

.memory-badge {
  color: var(--c-secondary);
}
</style>
