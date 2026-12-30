<script setup lang="ts">
/**
 * AssistantSidebar - 助手列表栏（三栏聊天主界面左栏）
 *
 * 列表 + 新建/编辑/复制/删除/设为默认；点击切换当前助手。
 */
import { ref, onMounted, onUnmounted } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'
import type { Assistant } from '@/types/assistant'

const store = useAssistantsStore()

const emit = defineEmits<{
  create: []
  edit: [assistant: Assistant]
}>()

// 右键/更多菜单
const menuAssistantId = ref<string | null>(null)
const menuStyle = ref<Record<string, string>>({})

function openMenu(e: MouseEvent, assistant: Assistant) {
  e.preventDefault()
  e.stopPropagation()
  menuAssistantId.value = assistant.id
  const menuW = 160
  let left = e.clientX
  if (left + menuW > window.innerWidth - 8) left = window.innerWidth - 8 - menuW
  menuStyle.value = { position: 'fixed', top: `${e.clientY + 4}px`, left: `${left}px` }
}

function closeMenu() {
  menuAssistantId.value = null
  confirmingDelete.value = false
}

function onDocClick() {
  closeMenu()
}

onMounted(() => document.addEventListener('click', onDocClick))
onUnmounted(() => document.removeEventListener('click', onDocClick))

function handleSelect(assistant: Assistant) {
  store.selectAssistant(assistant.id)
}

function handleEdit(assistant: Assistant) {
  closeMenu()
  emit('edit', assistant)
}

async function handleDuplicate(assistant: Assistant) {
  closeMenu()
  const created = await store.createAssistant({
    name: `${assistant.name} 副本`,
    emoji: assistant.emoji,
    description: assistant.description,
    systemPrompt: assistant.systemPrompt,
    modelProviderId: assistant.modelProviderId,
    modelId: assistant.modelId,
    settings: assistant.settings,
    mcpMode: assistant.mcpMode,
    mcpServers: assistant.mcpServers,
    tags: assistant.tags,
    memoryEnabled: assistant.memoryEnabled,
  })
  if (created) store.selectAssistant(created.id)
}

// 两步删除确认（项目约定：不用原生 confirm）
const confirmingDelete = ref(false)

async function handleDelete(assistant: Assistant) {
  if (!confirmingDelete.value) {
    confirmingDelete.value = true
    return
  }
  confirmingDelete.value = false
  closeMenu()
  await store.deleteAssistant(assistant.id)
}

async function handleSetDefault(assistant: Assistant) {
  closeMenu()
  await store.setDefault(assistant.id)
}
</script>

<template>
  <div class="assistant-sidebar">
    <div class="sidebar-header">
      <span class="sidebar-title">助手</span>
      <button class="icon-btn" title="新建助手" @click="emit('create')">
        <span class="material-symbols-outlined">add</span>
      </button>
    </div>

    <div class="assistant-list">
      <div
        v-for="assistant in store.assistants"
        :key="assistant.id"
        class="assistant-item"
        :class="{ active: store.currentAssistantId === assistant.id }"
        @click="handleSelect(assistant)"
        @contextmenu="openMenu($event, assistant)"
      >
        <span class="assistant-emoji">{{ assistant.emoji || '🤖' }}</span>
        <div class="assistant-info">
          <div class="assistant-name-row">
            <span class="assistant-name" :title="assistant.name">{{ assistant.name }}</span>
            <span v-if="assistant.isDefault" class="default-star material-symbols-outlined" title="默认助手">star</span>
          </div>
          <div class="assistant-badges">
            <span v-if="assistant.memoryEnabled" class="badge memory-badge" title="已启用记忆">记忆</span>
            <span v-if="assistant.modelId" class="badge model-badge" :title="assistant.modelId">{{ assistant.modelId }}</span>
          </div>
        </div>
        <button class="icon-btn item-more" title="更多" @click.stop="openMenu($event, assistant)">
          <span class="material-symbols-outlined">more_horiz</span>
        </button>
      </div>

      <div v-if="!store.assistants.length && !store.isLoading" class="empty-tip">
        暂无助手，点击 + 新建
      </div>
    </div>

    <!-- 上下文菜单 -->
    <Teleport to="body">
      <div v-if="menuAssistantId" class="assistant-ctx-menu" :style="menuStyle" @click.stop>
        <template v-for="a in [store.getAssistantById(menuAssistantId)]" :key="menuAssistantId">
          <template v-if="a">
            <button class="menu-item" @click="handleEdit(a)">
              <span class="material-symbols-outlined">edit</span>编辑
            </button>
            <button class="menu-item" @click="handleDuplicate(a)">
              <span class="material-symbols-outlined">content_copy</span>复制
            </button>
            <button class="menu-item" :disabled="a.isDefault" @click="handleSetDefault(a)">
              <span class="material-symbols-outlined">star</span>设为默认
            </button>
            <button class="menu-item danger" @click="handleDelete(a)">
              <span class="material-symbols-outlined">delete</span>{{ confirmingDelete ? '确认删除？' : '删除' }}
            </button>
          </template>
        </template>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.assistant-sidebar {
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

.icon-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

.assistant-list {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}

.assistant-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 8px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease;
  position: relative;
}

.assistant-item:hover {
  background: var(--bg-card);
}

.assistant-item.active {
  background: var(--c-primary-dim);
}

.assistant-emoji {
  font-size: 20px;
  flex-shrink: 0;
  width: 28px;
  text-align: center;
}

.assistant-info {
  flex: 1;
  min-width: 0;
}

.assistant-name-row {
  display: flex;
  align-items: center;
  gap: 4px;
}

.assistant-name {
  font-size: 0.85rem;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.default-star {
  font-size: 14px;
  color: var(--c-primary);
  flex-shrink: 0;
}

.assistant-badges {
  display: flex;
  gap: 4px;
  margin-top: 2px;
  overflow: hidden;
}

.badge {
  font-size: 0.65rem;
  padding: 0 5px;
  border-radius: 3px;
  line-height: 1.5;
  white-space: nowrap;
}

.memory-badge {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.model-badge {
  background: var(--bg-main);
  color: var(--c-text-muted);
  max-width: 110px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item-more {
  opacity: 0;
  flex-shrink: 0;
}

.assistant-item:hover .item-more {
  opacity: 1;
}

.empty-tip {
  padding: 20px 12px;
  text-align: center;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.assistant-ctx-menu {
  min-width: 160px;
  padding: 6px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
  z-index: 1100;
}

.menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.menu-item:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.menu-item:disabled {
  opacity: 0.4;
  cursor: default;
}

.menu-item.danger:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.menu-item .material-symbols-outlined {
  font-size: 16px;
}
</style>
