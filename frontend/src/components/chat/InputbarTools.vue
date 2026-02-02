<script setup lang="ts">
/**
 * Inputbar Tools Component
 * Tool buttons container for chat input area
 * Supports web search, knowledge base, thinking mode, etc.
 */
import { computed } from 'vue'
import WebSearchButton from './tools/WebSearchButton.vue'
import KnowledgeButton from './tools/KnowledgeButton.vue'
import ThinkingButton from './tools/ThinkingButton.vue'
import type { ReasoningEffort } from '@/services/ai'

defineProps<{
  webSearchEnabled?: boolean
  knowledgeEnabled?: boolean
  thinkingEffort?: ReasoningEffort
  selectedKnowledgeBases?: string[]
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:webSearchEnabled': [value: boolean]
  'update:knowledgeEnabled': [value: boolean]
  'update:thinkingEffort': [value: ReasoningEffort]
  'update:selectedKnowledgeBases': [value: string[]]
}>()

// Tool visibility based on feature flags (can be extended)
const showWebSearch = computed(() => true)
const showKnowledge = computed(() => true)
const showThinking = computed(() => true)
</script>

<template>
  <div class="inputbar-tools">
    <!-- Web Search Toggle -->
    <WebSearchButton
      v-if="showWebSearch"
      :enabled="webSearchEnabled"
      :disabled="disabled"
      @update:enabled="emit('update:webSearchEnabled', $event)"
    />

    <!-- Knowledge Base Toggle -->
    <KnowledgeButton
      v-if="showKnowledge"
      :enabled="knowledgeEnabled"
      :selected-bases="selectedKnowledgeBases"
      :disabled="disabled"
      @update:enabled="emit('update:knowledgeEnabled', $event)"
      @update:selected-bases="emit('update:selectedKnowledgeBases', $event)"
    />

    <!-- Thinking Mode Selector -->
    <ThinkingButton
      v-if="showThinking"
      :effort="thinkingEffort"
      :disabled="disabled"
      @update:effort="emit('update:thinkingEffort', $event)"
    />
  </div>
</template>

<style scoped>
.inputbar-tools {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
}
</style>
