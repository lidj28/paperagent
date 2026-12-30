<script setup lang="ts">
/**
 * TopicSidebar - 话题列表栏（三栏聊天主界面中栏）
 *
 * 新建/置顶/重命名/删除；排序以后端为准（pinned + lastMessageAt）。
 */
import { ref, nextTick } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'
import type { Topic } from '@/types/assistant'

const store = useAssistantsStore()

// 内联重命名
const renamingTopicId = ref<string | null>(null)
const renameText = ref('')
const renameInputRef = ref<HTMLInputElement | null>(null)

// 两步删除确认（项目约定：不用原生 confirm）
const confirmDeleteId = ref<string | null>(null)

async function handleCreate() {
  await store.createTopic()
}

function startRename(topic: Topic) {
  renamingTopicId.value = topic.id
  renameText.value = topic.name
  confirmDeleteId.value = null
  nextTick(() => renameInputRef.value?.focus())
}

async function commitRename() {
  const id = renamingTopicId.value
  const name = renameText.value.trim()
  renamingTopicId.value = null
  if (id && name) {
    await store.updateTopic(id, { name })
  }
}

function cancelRename() {
  renamingTopicId.value = null
}

async function togglePin(topic: Topic) {
  const ok = await store.updateTopic(topic.id, { pinned: !topic.pinned })
  // 置顶影响排序，从后端拉取最新顺序
  if (ok && store.currentAssistantId) {
    await store.loadTopics(store.currentAssistantId)
  }
}

async function handleDelete(topic: Topic) {
  if (confirmDeleteId.value !== topic.id) {
    confirmDeleteId.value = topic.id
    return
  }
  confirmDeleteId.value = null
  await store.deleteTopic(topic.id)
}

function formatTime(t?: string | null): string {
  if (!t) return ''
  const d = new Date(t)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' })
}
</script>

<template>
  <div class="topic-sidebar">
    <div class="sidebar-header">
      <span class="sidebar-title">话题</span>
      <button class="icon-btn" title="新建话题" :disabled="!store.currentAssistantId" @click="handleCreate">
        <span class="material-symbols-outlined">add</span>
      </button>
    </div>

    <div class="topic-list">
      <div
        v-for="topic in store.topics"
        :key="topic.id"
        class="topic-item"
        :class="{ active: store.currentTopicId === topic.id }"
        @click="store.selectTopic(topic.id)"
      >
        <span v-if="topic.pinned" class="pin-icon material-symbols-outlined">keep</span>

        <input
          v-if="renamingTopicId === topic.id"
          ref="renameInputRef"
          v-model="renameText"
          class="rename-input"
          @click.stop
          @keydown.enter="commitRename"
          @keydown.esc="cancelRename"
          @blur="commitRename"
        />
        <div v-else class="topic-info">
          <span class="topic-name" :title="topic.name">{{ topic.name }}</span>
          <span class="topic-meta">{{ topic.messageCount }} 条 · {{ formatTime(topic.lastMessageAt ?? topic.createdAt) }}</span>
        </div>

        <div class="topic-actions" @click.stop>
          <button class="icon-btn sm" :title="topic.pinned ? '取消置顶' : '置顶'" @click="togglePin(topic)">
            <span class="material-symbols-outlined">{{ topic.pinned ? 'keep_off' : 'keep' }}</span>
          </button>
          <button class="icon-btn sm" title="重命名" @click="startRename(topic)">
            <span class="material-symbols-outlined">edit</span>
          </button>
          <button
            class="icon-btn sm danger"
            :title="confirmDeleteId === topic.id ? '再次点击确认删除' : '删除'"
            :class="{ confirming: confirmDeleteId === topic.id }"
            @click="handleDelete(topic)"
          >
            <span class="material-symbols-outlined">{{ confirmDeleteId === topic.id ? 'warning' : 'delete' }}</span>
          </button>
        </div>
      </div>

      <div v-if="store.topicsLoading" class="empty-tip">加载中…</div>
      <div v-else-if="!store.topics.length" class="empty-tip">
        <template v-if="store.currentAssistantId">
          暂无话题<br />
          <button class="btn-ghost start-btn" @click="handleCreate">开始新对话</button>
        </template>
        <template v-else>先选择一个助手</template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.topic-sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-panel);
  border-right: 1px solid var(--c-border);
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
}

.sidebar-title {
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--c-text-main);
  letter-spacing: 1px;
}

.icon-btn {
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.icon-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.icon-btn:disabled {
  opacity: 0.4;
  cursor: default;
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

.icon-btn.sm {
  width: 22px;
  height: 22px;
}

.icon-btn.sm .material-symbols-outlined {
  font-size: 15px;
}

.icon-btn.danger:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.icon-btn.confirming {
  color: var(--c-alert);
}

.topic-list {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}

.topic-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 8px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.topic-item:hover {
  background: var(--bg-card);
}

.topic-item.active {
  background: var(--c-primary-dim);
}

.pin-icon {
  font-size: 14px;
  color: var(--c-primary);
  flex-shrink: 0;
}

.topic-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.topic-name {
  font-size: 0.82rem;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.topic-meta {
  font-size: 0.68rem;
  color: var(--c-text-muted);
}

.rename-input {
  flex: 1;
  min-width: 0;
  padding: 3px 6px;
  font-size: 0.82rem;
  background: var(--bg-main);
  border: 1px solid var(--c-primary);
  border-radius: 4px;
  color: var(--c-text-main);
  outline: none;
}

.topic-actions {
  display: none;
  gap: 2px;
  flex-shrink: 0;
}

.topic-item:hover .topic-actions {
  display: flex;
}

.empty-tip {
  padding: 24px 12px;
  text-align: center;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 2;
}

.start-btn {
  margin-top: 6px;
  padding: 4px 14px;
  font-size: 0.8rem;
}
</style>
