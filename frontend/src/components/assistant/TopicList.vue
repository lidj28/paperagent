<script setup lang="ts">
import { ref, onMounted } from 'vue'
import type { Topic } from '@/types/assistant'
import * as assistantsApi from '@/api/assistants'

const props = defineProps<{
  assistantId: string
  activeTopicId: string | null
}>()

const emit = defineEmits<{
  select: [topic: Topic]
  create: []
  delete: [topic: Topic]
  rename: [topic: Topic, name: string]
  pin: [topic: Topic]
}>()

const topics = ref<Topic[]>([])
const loading = ref(false)
const renamingId = ref<string | null>(null)
const renameValue = ref('')

async function loadTopics() {
  loading.value = true
  try {
    const result = await assistantsApi.getTopics(props.assistantId)
    topics.value = result.topics
  } catch (err) {
    console.error('Failed to load topics:', err)
  } finally {
    loading.value = false
  }
}

function startRename(topic: Topic) {
  renamingId.value = topic.id
  renameValue.value = topic.name
}

function confirmRename(topic: Topic) {
  if (renameValue.value.trim() && renameValue.value !== topic.name) {
    emit('rename', topic, renameValue.value.trim())
  }
  renamingId.value = null
}

onMounted(loadTopics)

defineExpose({ loadTopics })
</script>

<template>
  <div class="topic-list">
    <div class="topic-header">
      <span class="section-label">CONVERSATIONS</span>
      <button class="icon-btn" title="New conversation" @click="emit('create')">
        <span class="material-symbols-outlined">add</span>
      </button>
    </div>

    <div v-if="loading" class="loading-hint">Loading...</div>

    <template v-else>
      <div
        v-for="t in topics" :key="t.id"
        class="topic-item"
        :class="{ active: t.id === activeTopicId, pinned: t.pinned }"
        @click="emit('select', t)"
      >
        <span v-if="t.pinned" class="pin-icon material-symbols-outlined">push_pin</span>
        <span v-else class="material-symbols-outlined topic-icon">chat_bubble_outline</span>

        <div class="topic-info" v-if="renamingId !== t.id">
          <span class="topic-name">{{ t.name }}</span>
          <span class="topic-meta">{{ t.messageCount }} messages</span>
        </div>
        <input
          v-else
          v-model="renameValue"
          class="rename-input"
          @keyup.enter="confirmRename(t)"
          @blur="confirmRename(t)"
          @click.stop
          autofocus
        />

        <div class="topic-actions" @click.stop>
          <button class="icon-btn" :title="t.pinned ? 'Unpin' : 'Pin'" @click="emit('pin', t)">
            <span class="material-symbols-outlined">{{ t.pinned ? 'push_pin' : 'push_pin' }}</span>
          </button>
          <button class="icon-btn" title="Rename" @click="startRename(t)">
            <span class="material-symbols-outlined">edit</span>
          </button>
          <button class="icon-btn danger" title="Delete" @click="emit('delete', t)">
            <span class="material-symbols-outlined">delete</span>
          </button>
        </div>
      </div>

      <div v-if="!topics.length" class="empty-hint" @click="emit('create')">
        <span class="material-symbols-outlined">add_circle_outline</span>
        <span>Start a conversation</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.topic-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.topic-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 8px;
}

.section-label {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
}

.topic-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
  border: 1px solid transparent;
}

.topic-item:hover {
  background: var(--c-primary-dim);
}

.topic-item.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
}

.topic-icon,
.pin-icon {
  font-size: 16px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.pin-icon {
  color: var(--c-primary);
  font-size: 14px;
}

.topic-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.topic-name {
  font-size: 13px;
  color: var(--c-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.topic-meta {
  font-size: 11px;
  color: var(--c-text-muted);
}

.rename-input {
  flex: 1;
  background: var(--bg-panel);
  border: 1px solid var(--c-primary);
  border-radius: 4px;
  padding: 2px 6px;
  color: var(--c-text);
  font-size: 13px;
  outline: none;
}

.topic-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
}

.topic-item:hover .topic-actions {
  opacity: 1;
}

.icon-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 3px;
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
  font-size: 14px;
}

.loading-hint {
  padding: 16px;
  text-align: center;
  color: var(--c-text-muted);
  font-size: 12px;
}

.empty-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 12px;
  color: var(--c-text-muted);
  font-size: 12px;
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
</style>
