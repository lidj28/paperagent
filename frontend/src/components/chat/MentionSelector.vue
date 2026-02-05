<script setup lang="ts">
/**
 * Mention Selector Component
 * Popup for selecting @mentions (skills, knowledge bases, tools, files)
 * 对标 Cherry-Studio @提及系统
 */
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import type { Skill } from '@/types/skill'
import type { KnowledgeBase } from '@/types/knowledge'

export interface MentionItem {
  id: string
  type: 'skill' | 'knowledge' | 'tool' | 'file' | 'prompt'
  name: string
  description?: string
  icon?: string
  data?: any
}

const props = defineProps<{
  visible: boolean
  query: string
  position: { x: number; y: number }
  skills?: Skill[]
  knowledgeBases?: KnowledgeBase[]
  tools?: { id: string; name: string; description?: string }[]
  recentFiles?: { id: string; name: string; path: string }[]
}>()

const emit = defineEmits<{
  select: [item: MentionItem]
  close: []
}>()

// State
const selectedIndex = ref(0)
const activeCategory = ref<'all' | 'skill' | 'knowledge' | 'tool' | 'file'>('all')
const containerRef = ref<HTMLElement | null>(null)

// Build mention items
const allItems = computed<MentionItem[]>(() => {
  const items: MentionItem[] = []

  // Skills
  if (props.skills) {
    for (const skill of props.skills) {
      items.push({
        id: skill.id,
        type: 'skill',
        name: skill.name,
        description: skill.description,
        icon: skill.avatar || 'psychology',
        data: skill,
      })
    }
  }

  // Knowledge bases
  if (props.knowledgeBases) {
    for (const kb of props.knowledgeBases) {
      items.push({
        id: kb.id,
        type: 'knowledge',
        name: kb.name,
        description: kb.description || `${kb.documentCount} 文档`,
        icon: 'folder',
        data: kb,
      })
    }
  }

  // Tools
  if (props.tools) {
    for (const tool of props.tools) {
      items.push({
        id: tool.id,
        type: 'tool',
        name: tool.name,
        description: tool.description,
        icon: 'build',
        data: tool,
      })
    }
  }

  // Recent files
  if (props.recentFiles) {
    for (const file of props.recentFiles) {
      items.push({
        id: file.id,
        type: 'file',
        name: file.name,
        description: file.path,
        icon: getFileIcon(file.name),
        data: file,
      })
    }
  }

  return items
})

// Filtered items
const filteredItems = computed(() => {
  let items = allItems.value

  // Filter by category
  if (activeCategory.value !== 'all') {
    items = items.filter(item => item.type === activeCategory.value)
  }

  // Filter by query
  if (props.query) {
    const query = props.query.toLowerCase()
    items = items.filter(item =>
      item.name.toLowerCase().includes(query) ||
      item.description?.toLowerCase().includes(query)
    )
  }

  return items
})

// Category counts
const categoryCounts = computed(() => ({
  all: allItems.value.length,
  skill: allItems.value.filter(i => i.type === 'skill').length,
  knowledge: allItems.value.filter(i => i.type === 'knowledge').length,
  tool: allItems.value.filter(i => i.type === 'tool').length,
  file: allItems.value.filter(i => i.type === 'file').length,
}))

// Reset selection when items change
watch(filteredItems, () => {
  selectedIndex.value = 0
})

// Keyboard navigation
function handleKeyDown(e: KeyboardEvent) {
  if (!props.visible) return

  switch (e.key) {
    case 'ArrowDown':
      e.preventDefault()
      selectedIndex.value = Math.min(selectedIndex.value + 1, filteredItems.value.length - 1)
      scrollToSelected()
      break
    case 'ArrowUp':
      e.preventDefault()
      selectedIndex.value = Math.max(selectedIndex.value - 1, 0)
      scrollToSelected()
      break
    case 'Enter':
      e.preventDefault()
      if (filteredItems.value[selectedIndex.value]) {
        emit('select', filteredItems.value[selectedIndex.value])
      }
      break
    case 'Escape':
      e.preventDefault()
      emit('close')
      break
    case 'Tab':
      e.preventDefault()
      // Cycle through categories
      const categories: typeof activeCategory.value[] = ['all', 'skill', 'knowledge', 'tool', 'file']
      const currentIdx = categories.indexOf(activeCategory.value)
      activeCategory.value = categories[(currentIdx + 1) % categories.length]
      break
  }
}

function scrollToSelected() {
  nextTick(() => {
    const selected = containerRef.value?.querySelector('.item.selected')
    selected?.scrollIntoView({ block: 'nearest' })
  })
}

// Get file icon based on extension
function getFileIcon(filename: string): string {
  const ext = filename.split('.').pop()?.toLowerCase()
  const icons: Record<string, string> = {
    pdf: 'picture_as_pdf',
    doc: 'description',
    docx: 'description',
    txt: 'article',
    md: 'article',
    py: 'code',
    js: 'code',
    ts: 'code',
    json: 'data_object',
    csv: 'table_chart',
    xlsx: 'table_chart',
    png: 'image',
    jpg: 'image',
    jpeg: 'image',
  }
  return icons[ext || ''] || 'insert_drive_file'
}

// Get type label
function getTypeLabel(type: MentionItem['type']): string {
  const labels: Record<string, string> = {
    skill: '技能',
    knowledge: '知识库',
    tool: '工具',
    file: '文件',
    prompt: '提示词',
  }
  return labels[type] || type
}

// Get type color
function getTypeColor(type: MentionItem['type']): string {
  const colors: Record<string, string> = {
    skill: 'var(--c-primary)',
    knowledge: '#3498db',
    tool: '#e67e22',
    file: '#9b59b6',
    prompt: '#1abc9c',
  }
  return colors[type] || 'var(--c-text-muted)'
}

// Lifecycle
onMounted(() => {
  window.addEventListener('keydown', handleKeyDown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeyDown)
})
</script>

<template>
  <Teleport to="body">
    <Transition name="fade">
      <div
        v-if="visible"
        ref="containerRef"
        class="mention-selector"
        :style="{
          left: `${position.x}px`,
          top: `${position.y}px`,
        }"
      >
        <!-- Header -->
        <div class="selector-header">
          <span class="title">选择提及</span>
          <span class="hint">Tab 切换分类 · ↑↓ 选择 · Enter 确认</span>
        </div>

        <!-- Category Tabs -->
        <div class="category-tabs">
          <button
            class="category-tab"
            :class="{ active: activeCategory === 'all' }"
            @click="activeCategory = 'all'"
          >
            全部
            <span class="count">{{ categoryCounts.all }}</span>
          </button>
          <button
            v-if="categoryCounts.skill > 0"
            class="category-tab"
            :class="{ active: activeCategory === 'skill' }"
            @click="activeCategory = 'skill'"
          >
            <span class="material-symbols-outlined">psychology</span>
            技能
          </button>
          <button
            v-if="categoryCounts.knowledge > 0"
            class="category-tab"
            :class="{ active: activeCategory === 'knowledge' }"
            @click="activeCategory = 'knowledge'"
          >
            <span class="material-symbols-outlined">folder</span>
            知识库
          </button>
          <button
            v-if="categoryCounts.tool > 0"
            class="category-tab"
            :class="{ active: activeCategory === 'tool' }"
            @click="activeCategory = 'tool'"
          >
            <span class="material-symbols-outlined">build</span>
            工具
          </button>
          <button
            v-if="categoryCounts.file > 0"
            class="category-tab"
            :class="{ active: activeCategory === 'file' }"
            @click="activeCategory = 'file'"
          >
            <span class="material-symbols-outlined">attach_file</span>
            文件
          </button>
        </div>

        <!-- Items List -->
        <div class="items-list">
          <div
            v-for="(item, index) in filteredItems"
            :key="item.id"
            class="item"
            :class="{ selected: index === selectedIndex }"
            @click="emit('select', item)"
            @mouseenter="selectedIndex = index"
          >
            <div class="item-icon" :style="{ color: getTypeColor(item.type) }">
              <span class="material-symbols-outlined">{{ item.icon }}</span>
            </div>
            <div class="item-info">
              <div class="item-name">
                {{ item.name }}
                <span class="item-type" :style="{ background: getTypeColor(item.type) + '20', color: getTypeColor(item.type) }">
                  {{ getTypeLabel(item.type) }}
                </span>
              </div>
              <div v-if="item.description" class="item-desc">
                {{ item.description }}
              </div>
            </div>
          </div>

          <!-- Empty State -->
          <div v-if="filteredItems.length === 0" class="empty-state">
            <span class="material-symbols-outlined">search_off</span>
            <span>没有找到匹配项</span>
          </div>
        </div>

        <!-- Footer -->
        <div class="selector-footer">
          <span class="tip">
            <span class="material-symbols-outlined">lightbulb</span>
            输入 @ 后跟名称快速筛选
          </span>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.mention-selector {
  position: fixed;
  width: 360px;
  max-height: 400px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  z-index: 1100;
}

/* Header */
.selector-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid var(--c-border);
}

.title {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.hint {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

/* Category Tabs */
.category-tabs {
  display: flex;
  gap: 4px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--c-border);
  overflow-x: auto;
}

.category-tab {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
}

.category-tab:hover {
  border-color: var(--c-primary-dim);
  color: var(--c-text-main);
}

.category-tab.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.category-tab .material-symbols-outlined {
  font-size: 14px;
}

.category-tab .count {
  padding: 1px 5px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 8px;
  font-size: 0.65rem;
}

/* Items List */
.items-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.item:hover,
.item.selected {
  background: var(--c-primary-dim);
}

.item-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-main);
  border-radius: 8px;
  flex-shrink: 0;
}

.item-icon .material-symbols-outlined {
  font-size: 20px;
}

.item-info {
  flex: 1;
  min-width: 0;
}

.item-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 4px;
}

.item-type {
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.65rem;
  font-weight: 500;
}

.item-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Empty State */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 32px 16px;
  color: var(--c-text-muted);
}

.empty-state .material-symbols-outlined {
  font-size: 32px;
  opacity: 0.3;
}

/* Footer */
.selector-footer {
  padding: 10px 16px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.tip {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.tip .material-symbols-outlined {
  font-size: 14px;
  color: var(--c-primary);
}

/* Animation */
.fade-enter-active,
.fade-leave-active {
  transition: all 0.15s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}

/* Scrollbar */
.items-list::-webkit-scrollbar {
  width: 4px;
}

.items-list::-webkit-scrollbar-track {
  background: transparent;
}

.items-list::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 2px;
}
</style>
