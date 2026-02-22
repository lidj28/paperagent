<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import type { Assistant, AssistantCreateRequest, AssistantUpdateRequest, AssistantSettings } from '@/types/assistant'
import { DEFAULT_ASSISTANT_SETTINGS } from '@/types/assistant'
import { useSkillsStore } from '@/stores/skills'

const props = defineProps<{
  assistant?: Assistant | null
}>()

const emit = defineEmits<{
  save: [data: AssistantCreateRequest | AssistantUpdateRequest]
  cancel: []
}>()

const isEditing = computed(() => !!props.assistant)
const skillsStore = useSkillsStore()

// Form state
const name = ref(props.assistant?.name ?? '')
const emoji = ref(props.assistant?.emoji ?? '🤖')
const description = ref(props.assistant?.description ?? '')
const skillId = ref<string | null>(props.assistant?.skillId ?? null)
const systemPrompt = ref(props.assistant?.systemPrompt ?? '')
const tags = ref(props.assistant?.tags?.join(', ') ?? '')
const memoryEnabled = ref(props.assistant?.memoryEnabled ?? false)
const mcpMode = ref(props.assistant?.mcpMode ?? 'off')

// Settings
const contextCount = ref(props.assistant?.settings?.contextCount ?? DEFAULT_ASSISTANT_SETTINGS.contextCount)
const maxTokens = ref(props.assistant?.settings?.maxTokens ?? DEFAULT_ASSISTANT_SETTINGS.maxTokens)
const temperature = ref(props.assistant?.settings?.temperature ?? DEFAULT_ASSISTANT_SETTINGS.temperature)
const streamOutput = ref(props.assistant?.settings?.streamOutput ?? DEFAULT_ASSISTANT_SETTINGS.streamOutput)

// Available skills for selection
const availableSkills = computed(() => skillsStore.enabledSkills)

// When skill selection changes, auto-fill defaults if creating new assistant
watch(skillId, (newId) => {
  if (!newId || isEditing.value) return
  const skill = skillsStore.getSkill(newId)
  if (!skill) return
  // Only fill empty fields (don't overwrite user edits)
  if (!systemPrompt.value) systemPrompt.value = skill.systemPrompt || ''
  if (!description.value) description.value = skill.description || ''
})

// Emoji picker (simple list)
const emojis = ['🤖', '📑', '💻', '🌐', '🧪', '📊', '🎯', '🔬', '📝', '🎨', '🧠', '⚡']
const showEmojiPicker = ref(false)

function handleSave() {
  const settings: AssistantSettings = {
    contextCount: contextCount.value,
    maxTokens: maxTokens.value,
    temperature: temperature.value,
    streamOutput: streamOutput.value,
  }

  const parsedTags = tags.value
    .split(',')
    .map(t => t.trim())
    .filter(Boolean)

  const data = {
    name: name.value,
    emoji: emoji.value,
    description: description.value,
    skillId: skillId.value,
    systemPrompt: systemPrompt.value,
    tags: parsedTags,
    memoryEnabled: memoryEnabled.value,
    mcpMode: mcpMode.value,
    settings,
  }

  emit('save', data)
}
</script>

<template>
  <div class="assistant-editor">
    <!-- Header -->
    <div class="editor-header">
      <div class="header-left">
        <div class="emoji-trigger" @click="showEmojiPicker = !showEmojiPicker">
          <span class="current-emoji">{{ emoji }}</span>
          <span class="material-symbols-outlined arrow">expand_more</span>
        </div>
        <div v-if="showEmojiPicker" class="emoji-dropdown">
          <button
            v-for="e in emojis" :key="e"
            class="emoji-btn" :class="{ active: emoji === e }"
            @click="emoji = e; showEmojiPicker = false"
          >{{ e }}</button>
        </div>
        <input
          v-model="name" type="text"
          placeholder="Assistant name"
          class="name-input"
        />
      </div>
      <div class="header-actions">
        <button class="btn-ghost" @click="emit('cancel')">Cancel</button>
        <button class="btn-cyber" :disabled="!name.trim()" @click="handleSave">
          <span class="material-symbols-outlined">check</span>
          {{ isEditing ? 'Save' : 'Create' }}
        </button>
      </div>
    </div>

    <!-- Two-column layout -->
    <div class="editor-body">
      <!-- Left: System Prompt -->
      <div class="editor-left">
        <div class="section-header">
          <span class="material-symbols-outlined">edit_note</span>
          SYSTEM PROMPT
        </div>
        <textarea
          v-model="systemPrompt"
          placeholder="Instructions for the AI assistant..."
          class="prompt-textarea"
        ></textarea>
      </div>

      <!-- Right: Settings -->
      <div class="editor-right">
        <!-- Base Skill -->
        <div class="field compact">
          <label>BASE SKILL</label>
          <select v-model="skillId" class="input">
            <option :value="null">-- None (custom) --</option>
            <option v-for="s in availableSkills" :key="s.id" :value="s.id">
              {{ s.emoji || '🤖' }} {{ s.name }}
            </option>
          </select>
          <div v-if="skillId" class="skill-hint text-muted">
            Inherits prompt, model, and tools from this skill
          </div>
        </div>

        <!-- Description -->
        <div class="field compact">
          <label>DESCRIPTION</label>
          <input v-model="description" type="text" placeholder="Brief description" class="input" />
        </div>

        <!-- Context Settings -->
        <div class="settings-group">
          <div class="group-header">
            <span class="material-symbols-outlined">tune</span>
            SETTINGS
          </div>
          <div class="settings-grid">
            <div class="setting-item">
              <label>Context: <span class="value">{{ contextCount }}</span></label>
              <input v-model.number="contextCount" type="range" min="1" max="50" step="1" />
            </div>
            <div class="setting-item">
              <label>Temp: <span class="value">{{ temperature.toFixed(1) }}</span></label>
              <input v-model.number="temperature" type="range" min="0" max="2" step="0.1" />
            </div>
            <div class="setting-item">
              <label>Tokens: <span class="value">{{ maxTokens }}</span></label>
              <input v-model.number="maxTokens" type="range" min="256" max="16384" step="256" />
            </div>
            <div class="setting-item">
              <label>MCP</label>
              <select v-model="mcpMode" class="select-mini">
                <option value="off">Off</option>
                <option value="auto">Auto</option>
                <option value="manual">Manual</option>
              </select>
            </div>
          </div>
        </div>

        <!-- Feature Toggles -->
        <div class="feature-toggles">
          <label class="toggle-chip" :class="{ active: memoryEnabled }">
            <input type="checkbox" v-model="memoryEnabled" />
            <span class="material-symbols-outlined">psychology</span>
            Memory
          </label>
          <label class="toggle-chip" :class="{ active: streamOutput }">
            <input type="checkbox" v-model="streamOutput" />
            <span class="material-symbols-outlined">stream</span>
            Stream
          </label>
        </div>

        <!-- Tags -->
        <div class="field compact">
          <label>TAGS</label>
          <input v-model="tags" type="text" placeholder="tag1, tag2" class="input" />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.assistant-editor {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

.editor-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--c-border);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  position: relative;
}

.emoji-trigger {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 4px 8px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s;
}

.emoji-trigger:hover {
  border-color: var(--c-primary);
}

.current-emoji {
  font-size: 24px;
}

.arrow {
  font-size: 14px;
  color: var(--c-text-muted);
}

.emoji-dropdown {
  position: absolute;
  top: 100%;
  left: 0;
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 8px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  z-index: 100;
  width: 180px;
  box-shadow: 0 4px 12px rgba(0,0,0,0.3);
}

.emoji-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
  font-size: 18px;
  transition: all 0.15s;
}

.emoji-btn:hover {
  background: var(--c-primary-dim);
}

.emoji-btn.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.name-input {
  flex: 1;
  background: transparent;
  border: none;
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text);
  outline: none;
}

.name-input::placeholder {
  color: var(--c-text-muted);
}

.header-actions {
  display: flex;
  gap: 8px;
}

/* Two column body */
.editor-body {
  display: flex;
  gap: 16px;
  flex: 1;
  min-height: 0;
}

.editor-left {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.editor-right {
  width: 280px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.section-header {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
  margin-bottom: 6px;
}

.section-header .material-symbols-outlined {
  font-size: 14px;
  color: var(--c-primary);
}

.prompt-textarea {
  flex: 1;
  width: 100%;
  min-height: 120px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 12px;
  color: var(--c-text);
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  line-height: 1.6;
  resize: none;
  outline: none;
  transition: border-color 0.2s;
}

.prompt-textarea:focus {
  border-color: var(--c-primary);
}

.prompt-textarea::placeholder {
  color: var(--c-text-muted);
}

/* Fields */
.field.compact {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.field.compact label {
  font-size: 10px;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
}

.input {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  padding: 6px 10px;
  color: var(--c-text);
  font-size: 13px;
  outline: none;
  transition: border-color 0.2s;
}

.input:focus {
  border-color: var(--c-primary);
}

.skill-hint {
  font-size: 10px;
  line-height: 1.3;
  margin-top: 2px;
}

/* Settings Group */
.settings-group {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 10px;
}

.group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
  margin-bottom: 10px;
}

.group-header .material-symbols-outlined {
  font-size: 14px;
  color: var(--c-primary);
}

.settings-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.setting-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.setting-item label {
  font-size: 10px;
  color: var(--c-text-muted);
  display: flex;
  justify-content: space-between;
}

.setting-item .value {
  color: var(--c-primary);
  font-weight: 500;
}

.setting-item input[type="range"] {
  width: 100%;
  height: 4px;
  accent-color: var(--c-primary);
}

.select-mini {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  padding: 4px 6px;
  color: var(--c-text);
  font-size: 11px;
  cursor: pointer;
  outline: none;
}

/* Feature Toggles */
.feature-toggles {
  display: flex;
  gap: 8px;
}

.toggle-chip {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 11px;
  cursor: pointer;
  transition: all 0.2s;
}

.toggle-chip input {
  display: none;
}

.toggle-chip .material-symbols-outlined {
  font-size: 14px;
}

.toggle-chip:hover {
  border-color: var(--c-primary);
}

.toggle-chip.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

/* Buttons */
.btn-ghost {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-ghost:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.btn-cyber {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 14px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 6px;
  color: var(--c-primary);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-cyber:hover {
  background: var(--c-primary);
  color: var(--bg-main);
}

.btn-cyber:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-cyber .material-symbols-outlined {
  font-size: 16px;
}
</style>
