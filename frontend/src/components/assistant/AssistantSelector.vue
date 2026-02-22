<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'

const props = defineProps<{
  modelValue: string | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string | null]
}>()

const store = useAssistantsStore()
onMounted(() => store.initialize())

const assistants = computed(() => store.assistants)
const selected = computed(() =>
  props.modelValue ? store.getAssistantById(props.modelValue) : null
)
</script>

<template>
  <div class="assistant-selector">
    <span class="selector-icon material-symbols-outlined" title="助手">assistant</span>
    <select
      class="selector-select"
      :value="modelValue ?? ''"
      @change="emit('update:modelValue', ($event.target as HTMLSelectElement).value || null)"
      title="选择助手"
    >
      <option value="">无助手</option>
      <option v-for="a in assistants" :key="a.id" :value="a.id">
        {{ a.emoji }} {{ a.name }}
      </option>
    </select>
    <div v-if="selected" class="selector-info">
      <span v-if="selected.skillId" class="skill-badge" title="Has base skill">
        <span class="material-symbols-outlined">psychology</span>
      </span>
      <span v-if="selected.memoryEnabled" class="memory-badge" title="Memory enabled">
        <span class="material-symbols-outlined">neurology</span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.assistant-selector {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.selector-icon {
  font-size: 16px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.selector-select {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  padding: 4px 6px;
  color: var(--c-text);
  font-size: 12px;
  cursor: pointer;
  outline: none;
  max-width: 140px;
  min-width: 0;
  text-overflow: ellipsis;
  overflow: hidden;
}

.selector-select:focus {
  border-color: var(--c-primary);
}

.selector-info {
  display: flex;
  align-items: center;
  gap: 4px;
}

.skill-badge,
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

.skill-badge .material-symbols-outlined,
.memory-badge .material-symbols-outlined {
  font-size: 14px;
}

.memory-badge {
  color: var(--c-secondary);
}
</style>
