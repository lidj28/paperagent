<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'
import { usePromptLibraryStore } from '@/stores/promptLibrary'
import AssistantList from '@/components/assistant/AssistantList.vue'
import AssistantEditor from '@/components/assistant/AssistantEditor.vue'
import TopicList from '@/components/assistant/TopicList.vue'
import PromptLibraryPanel from '@/components/prompts/PromptLibraryPanel.vue'
import MemoryPanel from '@/components/memory/MemoryPanel.vue'
import type { Assistant, Topic } from '@/types/assistant'
import * as assistantsApi from '@/api/assistants'

const assistantsStore = useAssistantsStore()
const promptStore = usePromptLibraryStore()

// ==================== State ====================
type TabType = 'assistants' | 'prompts' | 'memory'
const activeTab = ref<TabType>('assistants')

const selectedAssistantId = ref<string | null>(null)
const showEditor = ref(false)
const editingAssistant = ref<Assistant | null>(null)
const selectedTopicId = ref<string | null>(null)

// Topic messages
const topicMessages = ref<Array<{ id: string; role: string; content: string; timestamp: string }>>([])
const loadingMessages = ref(false)

const topicListRef = ref<InstanceType<typeof TopicList> | null>(null)

// ==================== Computed ====================
const selectedAssistant = computed(() =>
  selectedAssistantId.value
    ? assistantsStore.assistants.find(a => a.id === selectedAssistantId.value) ?? null
    : null
)

// ==================== Actions ====================

function handleSelectAssistant(id: string) {
  selectedAssistantId.value = id
  selectedTopicId.value = null
  topicMessages.value = []
}

function handleCreateAssistant() {
  editingAssistant.value = null
  showEditor.value = true
}

function handleEditAssistant(assistant: Assistant) {
  editingAssistant.value = assistant
  showEditor.value = true
}

async function handleSaveAssistant(data: any) {
  if (editingAssistant.value) {
    await assistantsStore.updateAssistant(editingAssistant.value.id, data)
  } else {
    const created = await assistantsStore.createAssistant(data)
    if (created) {
      selectedAssistantId.value = created.id
    }
  }
  showEditor.value = false
}

async function handleDeleteAssistant(assistant: Assistant) {
  if (assistant.isBuiltIn) return
  if (!confirm(`Delete "${assistant.name}"? All topics and messages will be lost.`)) return
  await assistantsStore.deleteAssistant(assistant.id)
  if (selectedAssistantId.value === assistant.id) {
    selectedAssistantId.value = null
  }
}

async function handleSetDefault(assistant: Assistant) {
  await assistantsStore.setDefault(assistant.id)
}

// Topic handlers
async function handleSelectTopic(topic: Topic) {
  selectedTopicId.value = topic.id
  await loadTopicMessages(topic.id)
}

async function handleCreateTopic() {
  if (!selectedAssistantId.value) return
  try {
    const result = await assistantsApi.createTopic(selectedAssistantId.value)
    if (result.success) {
      topicListRef.value?.loadTopics()
      selectedTopicId.value = result.topic.id
      topicMessages.value = []
    }
  } catch (err) {
    console.error('Failed to create topic:', err)
  }
}

async function handleDeleteTopic(topic: Topic) {
  if (!confirm(`Delete "${topic.name}"?`)) return
  try {
    await assistantsApi.deleteTopic(topic.id)
    topicListRef.value?.loadTopics()
    if (selectedTopicId.value === topic.id) {
      selectedTopicId.value = null
      topicMessages.value = []
    }
  } catch (err) {
    console.error('Failed to delete topic:', err)
  }
}

async function handleRenameTopic(topic: Topic, name: string) {
  try {
    await assistantsApi.updateTopic(topic.id, { name })
    topicListRef.value?.loadTopics()
  } catch (err) {
    console.error('Failed to rename topic:', err)
  }
}

async function handlePinTopic(topic: Topic) {
  try {
    await assistantsApi.updateTopic(topic.id, { pinned: !topic.pinned })
    topicListRef.value?.loadTopics()
  } catch (err) {
    console.error('Failed to pin topic:', err)
  }
}

async function loadTopicMessages(topicId: string) {
  loadingMessages.value = true
  try {
    const result = await assistantsApi.getTopicMessages(topicId)
    topicMessages.value = result.messages
  } catch (err) {
    console.error('Failed to load messages:', err)
  } finally {
    loadingMessages.value = false
  }
}

// ==================== Lifecycle ====================
onMounted(async () => {
  await assistantsStore.initialize()
  await promptStore.initialize()

  // Auto-select first assistant
  if (assistantsStore.assistants.length > 0 && !selectedAssistantId.value) {
    selectedAssistantId.value = assistantsStore.assistants[0].id
  }
})
</script>

<template>
  <div class="assistants-view">
    <!-- Header -->
    <div class="view-header">
      <div>
        <h1>ASSISTANTS</h1>
        <p class="text-muted">Manage AI assistants, prompt templates, and memory</p>
      </div>
    </div>

    <!-- Stats -->
    <div class="stats-bar">
      <div class="stat">
        <span class="stat-value">{{ assistantsStore.assistants.length }}</span>
        <span class="stat-label">ASSISTANTS</span>
      </div>
      <div class="stat">
        <span class="stat-value text-cyan">{{ promptStore.templates.length }}</span>
        <span class="stat-label">TEMPLATES</span>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button class="tab" :class="{ active: activeTab === 'assistants' }" @click="activeTab = 'assistants'">
        <span class="material-symbols-outlined">smart_toy</span>
        ASSISTANTS
      </button>
      <button class="tab" :class="{ active: activeTab === 'prompts' }" @click="activeTab = 'prompts'">
        <span class="material-symbols-outlined">edit_note</span>
        PROMPTS
      </button>
      <button class="tab" :class="{ active: activeTab === 'memory' }" @click="activeTab = 'memory'">
        <span class="material-symbols-outlined">psychology</span>
        MEMORY
      </button>
    </div>

    <!-- Content -->
    <div class="tab-content">
      <!-- Assistants Tab -->
      <div v-show="activeTab === 'assistants'" class="assistants-layout">
        <!-- Left Panel: Assistant List -->
        <div class="left-panel">
          <AssistantList
            :assistants="assistantsStore.assistants"
            :active-id="selectedAssistantId"
            @select="handleSelectAssistant"
            @create="handleCreateAssistant"
            @edit="handleEditAssistant"
            @delete="handleDeleteAssistant"
            @set-default="handleSetDefault"
          />
        </div>

        <!-- Right Panel: Detail -->
        <div class="right-panel">
          <!-- Editor Mode -->
          <div v-if="showEditor" class="detail-card">
            <AssistantEditor
              :assistant="editingAssistant"
              @save="handleSaveAssistant"
              @cancel="showEditor = false"
            />
          </div>

          <!-- Detail View -->
          <template v-else-if="selectedAssistant">
            <!-- Assistant Info -->
            <div class="detail-card">
              <div class="detail-header">
                <span class="detail-emoji">{{ selectedAssistant.emoji }}</span>
                <div class="detail-info">
                  <h2>{{ selectedAssistant.name }}</h2>
                  <p v-if="selectedAssistant.description" class="text-muted">{{ selectedAssistant.description }}</p>
                </div>
                <button class="btn-ghost" @click="handleEditAssistant(selectedAssistant)">
                  <span class="material-symbols-outlined">edit</span>
                  EDIT
                </button>
              </div>

              <!-- Settings Summary -->
              <div class="settings-summary">
                <div class="setting-chip">
                  <span class="material-symbols-outlined">history</span>
                  Context: {{ selectedAssistant.settings?.contextCount ?? 5 }}
                </div>
                <div class="setting-chip">
                  <span class="material-symbols-outlined">thermostat</span>
                  Temp: {{ (selectedAssistant.settings?.temperature ?? 0.7).toFixed(1) }}
                </div>
                <div v-if="selectedAssistant.memoryEnabled" class="setting-chip active">
                  <span class="material-symbols-outlined">psychology</span>
                  Memory ON
                </div>
                <div class="setting-chip">
                  <span class="material-symbols-outlined">extension</span>
                  MCP: {{ selectedAssistant.mcpMode }}
                </div>
              </div>

              <!-- System Prompt Preview -->
              <div v-if="selectedAssistant.systemPrompt" class="prompt-preview">
                <div class="preview-label">SYSTEM PROMPT</div>
                <pre class="preview-text">{{ selectedAssistant.systemPrompt }}</pre>
              </div>
            </div>

            <!-- Topics -->
            <div class="detail-card">
              <TopicList
                ref="topicListRef"
                :assistant-id="selectedAssistant.id"
                :active-topic-id="selectedTopicId"
                @select="handleSelectTopic"
                @create="handleCreateTopic"
                @delete="handleDeleteTopic"
                @rename="handleRenameTopic"
                @pin="handlePinTopic"
              />
            </div>

            <!-- Topic Messages -->
            <div v-if="selectedTopicId" class="detail-card">
              <div class="messages-header">
                <span class="section-label">MESSAGES</span>
                <span class="message-count">{{ topicMessages.length }}</span>
              </div>
              <div v-if="loadingMessages" class="loading-hint">Loading messages...</div>
              <div v-else-if="topicMessages.length === 0" class="empty-hint">No messages yet</div>
              <div v-else class="messages-list">
                <div
                  v-for="msg in topicMessages" :key="msg.id"
                  class="message-item"
                  :class="msg.role"
                >
                  <span class="message-role">{{ msg.role }}</span>
                  <span class="message-text">{{ msg.content.slice(0, 200) }}{{ msg.content.length > 200 ? '...' : '' }}</span>
                </div>
              </div>
            </div>
          </template>

          <!-- No Selection -->
          <div v-else class="empty-state">
            <span class="material-symbols-outlined">smart_toy</span>
            <p>Select an assistant to view details</p>
          </div>
        </div>
      </div>

      <!-- Prompts Tab -->
      <div v-show="activeTab === 'prompts'">
        <PromptLibraryPanel />
      </div>

      <!-- Memory Tab -->
      <div v-show="activeTab === 'memory'">
        <MemoryPanel :assistant-id="selectedAssistantId ?? undefined" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.assistants-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
  padding: 16px 20px;
}

.view-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
  flex-shrink: 0;
}

.view-header h1 {
  font-size: 1.5rem;
  margin-bottom: 2px;
}

.text-muted {
  color: var(--c-text-muted);
  font-size: 0.8rem;
}

.stats-bar {
  display: flex;
  gap: 32px;
  padding: 12px 20px;
  background: var(--bg-panel);
  border: var(--border-base);
  margin-bottom: 16px;
  flex-shrink: 0;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stat-value {
  font-size: 1.3rem;
  font-weight: 700;
}

.stat-label {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
}

.text-cyan { color: var(--c-primary); }

.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 16px;
  flex-shrink: 0;
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.tab:hover {
  background: var(--c-primary-dim);
}

.tab.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.tab .material-symbols-outlined {
  font-size: 16px;
}

/* Tab Content - fills remaining space */
.tab-content {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

/* Assistants Layout */
.assistants-layout {
  display: flex;
  gap: 16px;
  height: 100%;
}

.left-panel {
  width: 260px;
  flex-shrink: 0;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 8px;
  padding: 12px;
  overflow-y: auto;
}

.right-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  overflow-y: auto;
}

.detail-card {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 8px;
  padding: 16px;
  flex-shrink: 0;
}

.detail-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.detail-emoji {
  font-size: 28px;
}

.detail-info {
  flex: 1;
}

.detail-info h2 {
  font-size: 16px;
  font-weight: 600;
  color: var(--c-text);
  margin: 0 0 2px;
}

.settings-summary {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.setting-chip {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  background: var(--c-primary-dim);
  border-radius: 10px;
  font-size: 10px;
  color: var(--c-text-muted);
}

.setting-chip .material-symbols-outlined {
  font-size: 12px;
}

.setting-chip.active {
  color: var(--c-secondary);
}

.prompt-preview {
  border-top: 1px solid var(--c-border);
  padding-top: 10px;
}

.preview-label {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
  margin-bottom: 6px;
}

.preview-text {
  font-size: 11px;
  color: var(--c-text);
  line-height: 1.5;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  padding: 10px;
  border-radius: 6px;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 120px;
  overflow-y: auto;
  margin: 0;
  font-family: 'JetBrains Mono', monospace;
}

.section-label {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
}

.messages-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.message-count {
  font-size: 10px;
  color: var(--c-text-muted);
  padding: 1px 6px;
  background: var(--c-primary-dim);
  border-radius: 8px;
}

.messages-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 150px;
  overflow-y: auto;
}

.message-item {
  display: flex;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 4px;
  font-size: 12px;
  align-items: flex-start;
}

.message-item.user {
  background: var(--c-primary-dim);
}

.message-item.assistant {
  background: var(--bg-main);
}

.message-item.system {
  background: var(--c-primary-dim);
}

.message-role {
  font-size: 9px;
  text-transform: uppercase;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
  flex-shrink: 0;
  width: 50px;
  padding-top: 2px;
}

.message-text {
  color: var(--c-text);
  line-height: 1.4;
  word-break: break-word;
}

.loading-hint,
.empty-hint {
  padding: 12px;
  text-align: center;
  color: var(--c-text-muted);
  font-size: 11px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  text-align: center;
  color: var(--c-text-muted);
}

.empty-state .material-symbols-outlined {
  font-size: 40px;
  opacity: 0.3;
  margin-bottom: 10px;
}

.empty-state p {
  font-size: 13px;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.7rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost .material-symbols-outlined {
  font-size: 14px;
}
</style>
