<script setup lang="ts">
/**
 * Knowledge Base List Component
 * Professional sidebar list with search, context menu, and rich cards
 */
import { ref, computed } from 'vue'
import type { KnowledgeBase } from '@/types/knowledge'
import { useKnowledgeStore } from '@/stores/knowledge'

const knowledgeStore = useKnowledgeStore()

const props = defineProps<{
  bases: KnowledgeBase[]
  selectedId: string | null
}>()

const emit = defineEmits<{
  select: [baseId: string]
  delete: [baseId: string]
  create: []
}>()

const searchQuery = ref('')
const contextMenuBase = ref<string | null>(null)
const contextMenuPos = ref({ x: 0, y: 0 })

// Filtered bases
const filteredBases = computed(() => {
  if (!searchQuery.value.trim()) return props.bases
  const q = searchQuery.value.toLowerCase()
  return props.bases.filter(b =>
    b.name.toLowerCase().includes(q) ||
    (b.description && b.description.toLowerCase().includes(q))
  )
})

// Format date
function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  const diffHours = Math.floor(diffMs / 3600000)
  const diffDays = Math.floor(diffMs / 86400000)

  if (diffMins < 1) return '刚刚'
  if (diffMins < 60) return `${diffMins} 分钟前`
  if (diffHours < 24) return `${diffHours} 小时前`
  if (diffDays < 7) return `${diffDays} 天前`
  return date.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
}

// Get status info
function getStatus(base: KnowledgeBase): { icon: string; cls: string; label: string } {
  const hasProcessing = base.items?.some(i => i.status === 'processing')
  const hasPending = base.items?.some(i => i.status === 'pending')
  const hasFailed = base.items?.some(i => i.status === 'failed')
  if (hasProcessing || hasPending) return { icon: 'progress_activity', cls: 'processing', label: '处理中' }
  if (hasFailed) return { icon: 'warning', cls: 'error', label: '有失败项' }
  return { icon: 'check_circle', cls: 'success', label: '就绪' }
}

// Context menu
function onContextMenu(e: MouseEvent, baseId: string) {
  e.preventDefault()
  contextMenuBase.value = baseId
  contextMenuPos.value = { x: e.clientX, y: e.clientY }
}

function closeContextMenu() {
  contextMenuBase.value = null
}

function handleContextDelete() {
  if (contextMenuBase.value) {
    emit('delete', contextMenuBase.value)
  }
  closeContextMenu()
}

// Get item count color
function getDocCountColor(count: number): string {
  if (count === 0) return 'var(--c-text-muted)'
  return 'var(--c-text-main)'
}
</script>

<template>
  <div class="knowledge-list" @click="closeContextMenu">
    <!-- Search -->
    <div class="list-header">
      <div class="search-box" :class="{ focused: false }">
        <span class="material-symbols-outlined search-icon">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索知识库..."
        />
        <button v-if="searchQuery" class="clear-btn" @click="searchQuery = ''">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>
    </div>

    <!-- List -->
    <div class="list-content">
      <TransitionGroup name="list" tag="div">
        <div
          v-for="base in filteredBases"
          :key="base.id"
          class="base-item"
          :class="{ selected: selectedId === base.id }"
          @click="emit('select', base.id)"
          @contextmenu="onContextMenu($event, base.id)"
        >
          <div class="base-icon" :class="getStatus(base).cls">
            <span class="material-symbols-outlined">menu_book</span>
          </div>
          <div class="base-info">
            <div class="base-name-row">
              <span class="base-name">{{ base.name }}</span>
              <span
                v-if="getStatus(base).cls !== 'success'"
                class="status-dot"
                :class="getStatus(base).cls"
                :title="getStatus(base).label"
              >
                <span class="material-symbols-outlined" :class="{ spinning: getStatus(base).cls === 'processing' }">
                  {{ getStatus(base).icon }}
                </span>
              </span>
            </div>
            <div class="base-desc" v-if="base.description">{{ base.description }}</div>
            <div class="base-meta">
              <span class="meta-item" :style="{ color: getDocCountColor(base.documentCount) }">
                <span class="material-symbols-outlined">description</span>
                {{ base.documentCount }}
              </span>
              <span class="meta-sep">·</span>
              <span class="meta-item">{{ formatDate(base.updatedAt) }}</span>
            </div>
          </div>
          <button
            class="more-btn"
            title="更多操作"
            @click.stop="onContextMenu($event, base.id)"
          >
            <span class="material-symbols-outlined">more_vert</span>
          </button>
        </div>
      </TransitionGroup>

      <!-- No results -->
      <div v-if="filteredBases.length === 0 && searchQuery" class="empty-list">
        <span class="material-symbols-outlined">search_off</span>
        <p>没有找到匹配的知识库</p>
      </div>

      <!-- Empty state -->
      <div v-if="bases.length === 0 && !knowledgeStore.isLoading" class="empty-list">
        <span class="material-symbols-outlined">folder_open</span>
        <p>暂无知识库</p>
        <button class="create-link" @click="emit('create')">
          <span class="material-symbols-outlined">add</span>
          创建知识库
        </button>
      </div>
      <div v-else-if="bases.length === 0 && knowledgeStore.isLoading" class="empty-list">
        <span class="material-symbols-outlined spinning">progress_activity</span>
        <p>加载中...</p>
      </div>
    </div>

    <!-- Context Menu -->
    <Teleport to="body">
      <div
        v-if="contextMenuBase"
        class="context-overlay"
        @click="closeContextMenu"
        @contextmenu.prevent="closeContextMenu"
      >
        <div
          class="context-menu"
          :style="{ left: contextMenuPos.x + 'px', top: contextMenuPos.y + 'px' }"
          @click.stop
        >
          <button class="ctx-item danger" @click="handleContextDelete">
            <span class="material-symbols-outlined">delete</span>
            删除知识库
          </button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.knowledge-list {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.list-header {
  padding: 12px 12px 8px;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  transition: border-color 0.2s;
}

.search-box:focus-within {
  border-color: var(--c-primary);
}

.search-icon {
  font-size: 17px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.search-box input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.83rem;
  min-width: 0;
}

.search-box input::placeholder {
  color: var(--c-text-muted);
}

.clear-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  padding: 0;
  flex-shrink: 0;
}

.clear-btn:hover {
  color: var(--c-text-main);
}

.clear-btn .material-symbols-outlined {
  font-size: 15px;
}

.list-content {
  flex: 1;
  overflow-y: auto;
  padding: 4px 8px 8px;
}

/* List transition */
.list-enter-active,
.list-leave-active {
  transition: all 0.25s ease;
}
.list-enter-from {
  opacity: 0;
  transform: translateX(-10px);
}
.list-leave-to {
  opacity: 0;
  transform: translateX(10px);
}

.base-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
  position: relative;
  margin-bottom: 2px;
}

.base-item:hover {
  background: var(--bg-main);
}

.base-item.selected {
  background: var(--c-primary-dim);
}

.base-item.selected::before {
  content: '';
  position: absolute;
  left: 0;
  top: 8px;
  bottom: 8px;
  width: 3px;
  background: var(--c-primary);
  border-radius: 0 2px 2px 0;
}

.base-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 8px;
  flex-shrink: 0;
  margin-top: 1px;
}

.base-icon .material-symbols-outlined {
  font-size: 19px;
  color: var(--c-primary);
}

.base-icon.processing {
  background: rgba(0, 200, 255, 0.1);
}

.base-icon.error {
  background: rgba(255, 62, 62, 0.1);
}

.base-icon.error .material-symbols-outlined {
  color: var(--c-alert);
}

.base-info {
  flex: 1;
  min-width: 0;
}

.base-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.base-name {
  font-size: 0.88rem;
  font-weight: 500;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  line-height: 1.3;
}

.status-dot {
  flex-shrink: 0;
  display: flex;
  align-items: center;
}

.status-dot .material-symbols-outlined {
  font-size: 14px;
}

.status-dot.processing {
  color: var(--c-primary);
}

.status-dot.error {
  color: var(--c-alert);
}

.base-desc {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin-top: 2px;
  line-height: 1.3;
}

.base-meta {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-top: 4px;
}

.meta-item {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.meta-item .material-symbols-outlined {
  font-size: 13px;
}

.meta-sep {
  opacity: 0.4;
}

.more-btn {
  position: absolute;
  right: 6px;
  top: 10px;
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 5px;
  opacity: 0;
  transition: all 0.15s ease;
  padding: 0;
}

.base-item:hover .more-btn {
  opacity: 0.7;
}

.more-btn:hover {
  opacity: 1 !important;
  background: var(--c-border);
}

.more-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Context Menu */
.context-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 10000;
}

.context-menu {
  position: fixed;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 4px;
  min-width: 160px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 10001;
}

.ctx-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 12px;
  background: transparent;
  border: none;
  border-radius: 5px;
  color: var(--c-text-main);
  font-size: 0.83rem;
  cursor: pointer;
  transition: background 0.15s;
}

.ctx-item:hover {
  background: var(--bg-main);
}

.ctx-item .material-symbols-outlined {
  font-size: 17px;
}

.ctx-item.danger {
  color: var(--c-alert);
}

.ctx-item.danger:hover {
  background: rgba(255, 62, 62, 0.1);
}

.empty-list {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  text-align: center;
  color: var(--c-text-muted);
}

.empty-list .material-symbols-outlined {
  font-size: 40px;
  opacity: 0.3;
  margin-bottom: 12px;
}

.empty-list p {
  font-size: 0.85rem;
  margin: 0 0 16px 0;
}

.create-link {
  display: flex;
  align-items: center;
  gap: 6px;
  background: transparent;
  border: 1px dashed var(--c-border);
  color: var(--c-text-muted);
  padding: 8px 16px;
  border-radius: 8px;
  font-size: 0.83rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.create-link:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.create-link .material-symbols-outlined {
  font-size: 18px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
