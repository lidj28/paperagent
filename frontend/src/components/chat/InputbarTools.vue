<script setup lang="ts">
/**
 * Inputbar Tools Component
 * Tool buttons container for chat input area
 * Manages menu exclusivity - only one menu can be open at a time
 */
import { ref, computed, provide } from 'vue'
import WebSearchButton from './tools/WebSearchButton.vue'
import KnowledgeButton from './tools/KnowledgeButton.vue'
import ThinkingButton from './tools/ThinkingButton.vue'
import McpToolsButton, { type McpMode } from './tools/McpToolsButton.vue'
import SkillsButton, { type SkillsMode } from './tools/SkillsButton.vue'
import type { ReasoningEffort } from '@/types/llm'

defineProps<{
  webSearchEnabled?: boolean
  knowledgeEnabled?: boolean
  thinkingEffort?: ReasoningEffort
  selectedKnowledgeBases?: string[]
  mcpMode?: McpMode
  selectedMcpServers?: string[]
  skillsMode?: SkillsMode
  selectedSkills?: string[]
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:webSearchEnabled': [value: boolean]
  'update:knowledgeEnabled': [value: boolean]
  'update:thinkingEffort': [value: ReasoningEffort]
  'update:selectedKnowledgeBases': [value: string[]]
  'update:mcpMode': [value: McpMode]
  'update:selectedMcpServers': [value: string[]]
  'update:skillsMode': [value: SkillsMode]
  'update:selectedSkills': [value: string[]]
}>()

// Active menu management - only one menu open at a time
const activeMenu = ref<string | null>(null)

function setActiveMenu(menuId: string | null) {
  activeMenu.value = menuId
}

// Provide to child components
provide('activeMenu', activeMenu)
provide('setActiveMenu', setActiveMenu)

// Tool visibility based on feature flags (can be extended)
const showWebSearch = computed(() => true)
const showKnowledge = computed(() => true)
const showThinking = computed(() => true)
const showMcp = computed(() => true)
const showSkills = computed(() => true)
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

    <!-- MCP Tools Toggle -->
    <McpToolsButton
      v-if="showMcp"
      :mode="mcpMode"
      :selected-servers="selectedMcpServers"
      :disabled="disabled"
      @update:mode="emit('update:mcpMode', $event)"
      @update:selected-servers="emit('update:selectedMcpServers', $event)"
    />

    <!-- Skills (.claude/skills/) Scope -->
    <SkillsButton
      v-if="showSkills"
      :mode="skillsMode"
      :selected-skills="selectedSkills"
      :disabled="disabled"
      @update:mode="emit('update:skillsMode', $event)"
      @update:selected-skills="emit('update:selectedSkills', $event)"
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
