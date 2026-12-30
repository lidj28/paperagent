<script setup lang="ts">
/**
 * AssistantsView - 助手聊天主界面（cherry-studio 式三栏）
 *
 * 助手列表 | 话题列表（可折叠） | 聊天区
 */
import { ref, watch, onMounted } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'
import { useProvidersStore } from '@/stores/providers'
import AssistantSidebar from '@/components/assistant-chat/AssistantSidebar.vue'
import TopicSidebar from '@/components/assistant-chat/TopicSidebar.vue'
import ChatArea from '@/components/assistant-chat/ChatArea.vue'
import AssistantEditDialog from '@/components/assistant-chat/AssistantEditDialog.vue'
import type { Assistant } from '@/types/assistant'

const store = useAssistantsStore()
const providersStore = useProvidersStore()

const SIDEBAR_KEY = 'assistants.showSidebar'
const TOPIC_KEY = 'assistants.showTopicSidebar'

/** 左侧栏整体（助手列表 + 话题列表）显隐，聊天区头部按钮切换 */
const showSidebar = ref(localStorage.getItem(SIDEBAR_KEY) !== '0')
const showTopicSidebar = ref(localStorage.getItem(TOPIC_KEY) !== '0')
watch(showSidebar, (v) => localStorage.setItem(SIDEBAR_KEY, v ? '1' : '0'))
watch(showTopicSidebar, (v) => localStorage.setItem(TOPIC_KEY, v ? '1' : '0'))

const showEditDialog = ref(false)
const editingAssistant = ref<Assistant | null>(null)

function openCreate() {
  editingAssistant.value = null
  showEditDialog.value = true
}

function openEdit(assistant: Assistant) {
  editingAssistant.value = assistant
  showEditDialog.value = true
}

function onSaved(assistant: Assistant) {
  // 新建后直接切换到新助手
  if (!editingAssistant.value) {
    store.selectAssistant(assistant.id)
  }
}

onMounted(async () => {
  await store.initialize()
  providersStore.initialize()
  // 默认选中：默认助手（无则第一个）
  if (!store.currentAssistantId && store.defaultAssistant) {
    store.selectAssistant(store.defaultAssistant.id)
  }
})
</script>

<template>
  <div class="assistants-view">
    <div v-if="showSidebar" class="pane assistant-pane">
      <AssistantSidebar @create="openCreate" @edit="openEdit" />
    </div>

    <div v-if="showSidebar && showTopicSidebar" class="pane topic-pane">
      <TopicSidebar />
    </div>

    <button
      v-if="showSidebar"
      class="topic-collapse-btn"
      :title="showTopicSidebar ? '收起话题栏' : '展开话题栏'"
      @click="showTopicSidebar = !showTopicSidebar"
    >
      <span class="material-symbols-outlined">
        {{ showTopicSidebar ? 'chevron_left' : 'chevron_right' }}
      </span>
    </button>

    <div class="pane chat-pane">
      <ChatArea :sidebar-hidden="!showSidebar" @toggle-sidebar="showSidebar = !showSidebar" />
    </div>

    <AssistantEditDialog
      v-if="showEditDialog"
      :assistant="editingAssistant"
      @close="showEditDialog = false"
      @saved="onSaved"
    />
  </div>
</template>

<style scoped>
.assistants-view {
  display: flex;
  /* 全出血：抵消 App 容器 padding */
  margin: -16px;
  height: calc(100% + 32px);
  overflow: hidden;
  position: relative;
}

.pane {
  height: 100%;
}

.assistant-pane {
  width: 230px;
  flex-shrink: 0;
}

.topic-pane {
  width: 210px;
  flex-shrink: 0;
}

.topic-collapse-btn {
  position: relative;
  width: 14px;
  flex-shrink: 0;
  background: var(--bg-panel);
  border: none;
  border-right: 1px solid var(--c-border);
  color: var(--c-text-muted);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}

.topic-collapse-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.topic-collapse-btn .material-symbols-outlined {
  font-size: 14px;
}

.chat-pane {
  flex: 1;
  min-width: 0;
}
</style>
