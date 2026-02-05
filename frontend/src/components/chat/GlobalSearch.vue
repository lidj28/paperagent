<script setup lang="ts">
/**
 * Global Search Component
 * Search across all chat sessions with filters
 */
import { ref, computed, watch } from 'vue'
import { useMessagesStore } from '@/stores/messages'
import type { MessageSearchResult, ChatSession } from '@/types/message'

const emit = defineEmits<{
  close: []
  selectMessage: [messageId: string, sessionId: string]
  selectSession: [sessionId: string]
}>()

const store = useMessagesStore()

// Search state
const searchQuery = ref('')
const activeTab = ref<'messages' | 'sessions'>('messages')
const selectedTags = ref<string[]>([])
const includeArchived = ref(false)
const dateFrom = ref('')
const dateTo = ref('')
const showFilters = ref(false)

// Results
const messageResults = ref<MessageSearchResult[]>([])
const sessionResults = ref<ChatSession[]>([])
const isSearching = ref(false)

// All available tags
const allTags = computed(() => store.getAllTags())

// Debounced search
let searchTimeout: ReturnType<typeof setTimeout> | null = null

watch([searchQuery, selectedTags, includeArchived, dateFrom, dateTo, activeTab], () => {
  if (searchTimeout) clearTimeout(searchTimeout)
  searchTimeout = setTimeout(performSearch, 300)
})

function performSearch() {
  if (!searchQuery.value.trim() && selectedTags.value.length === 0) {
    messageResults.value = []
    sessionResults.value = []
    return
  }

  isSearching.value = true

  try {
    if (activeTab.value === 'messages') {
      messageResults.value = store.globalSearch({
        text: searchQuery.value,
        tags: selectedTags.value.length > 0 ? selectedTags.value : undefined,
        includeArchived: includeArchived.value,
        dateFrom: dateFrom.value || undefined,
        dateTo: dateTo.value || undefined,
        limit: 50,
      })
    } else {
      sessionResults.value = store.searchSessions({
        text: searchQuery.value || undefined,
        tags: selectedTags.value.length > 0 ? selectedTags.value : undefined,
        includeArchived: includeArchived.value,
        dateFrom: dateFrom.value || undefined,
        dateTo: dateTo.value || undefined,
      })
    }
  } finally {
    isSearching.value = false
  }
}

function toggleTag(tag: string) {
  const index = selectedTags.value.indexOf(tag)
  if (index === -1) {
    selectedTags.value.push(tag)
  } else {
    selectedTags.value.splice(index, 1)
  }
}

function clearFilters() {
  selectedTags.value = []
  includeArchived.value = false
  dateFrom.value = ''
  dateTo.value = ''
}

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  return date.toLocaleDateString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function highlightText(text: string, query: string): string {
  if (!query) return text
  const regex = new RegExp(`(${query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi')
  return text.replace(regex, '<mark>$1</mark>')
}

function handleSelectMessage(result: MessageSearchResult) {
  if (result.session) {
    emit('selectMessage', result.message.id, result.session.id)
  }
}

function handleSelectSession(session: ChatSession) {
  emit('selectSession', session.id)
}
</script>

<template>
  <div class="global-search-overlay" @click.self="emit('close')">
    <div class="global-search">
      <!-- Header -->
      <div class="search-header">
        <div class="search-input-wrapper">
          <span class="material-symbols-outlined search-icon">search</span>
          <input
            v-model="searchQuery"
            type="text"
            placeholder="搜索所有对话..."
            autofocus
            @keydown.escape="emit('close')"
          />
          <button
            v-if="searchQuery"
            class="clear-btn"
            @click="searchQuery = ''"
          >
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <button class="close-btn" @click="emit('close')">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>

      <!-- Tabs -->
      <div class="search-tabs">
        <button
          class="tab"
          :class="{ active: activeTab === 'messages' }"
          @click="activeTab = 'messages'"
        >
          <span class="material-symbols-outlined">chat</span>
          消息
          <span v-if="messageResults.length" class="count">{{ messageResults.length }}</span>
        </button>
        <button
          class="tab"
          :class="{ active: activeTab === 'sessions' }"
          @click="activeTab = 'sessions'"
        >
          <span class="material-symbols-outlined">forum</span>
          会话
          <span v-if="sessionResults.length" class="count">{{ sessionResults.length }}</span>
        </button>
        <div class="tab-spacer" />
        <button
          class="filter-toggle"
          :class="{ active: showFilters }"
          @click="showFilters = !showFilters"
        >
          <span class="material-symbols-outlined">filter_list</span>
          筛选
        </button>
      </div>

      <!-- Filters -->
      <div v-if="showFilters" class="filters-panel">
        <!-- Tags -->
        <div v-if="allTags.length > 0" class="filter-group">
          <label>标签</label>
          <div class="tags-list">
            <button
              v-for="tag in allTags"
              :key="tag"
              class="tag-chip"
              :class="{ selected: selectedTags.includes(tag) }"
              @click="toggleTag(tag)"
            >
              {{ tag }}
            </button>
          </div>
        </div>

        <!-- Date range -->
        <div class="filter-group">
          <label>日期范围</label>
          <div class="date-inputs">
            <input v-model="dateFrom" type="date" placeholder="开始日期" />
            <span>至</span>
            <input v-model="dateTo" type="date" placeholder="结束日期" />
          </div>
        </div>

        <!-- Options -->
        <div class="filter-group">
          <label class="checkbox-label">
            <input v-model="includeArchived" type="checkbox" />
            包含已归档
          </label>
        </div>

        <button class="clear-filters-btn" @click="clearFilters">
          <span class="material-symbols-outlined">clear_all</span>
          清除筛选
        </button>
      </div>

      <!-- Results -->
      <div class="search-results">
        <!-- Loading -->
        <div v-if="isSearching" class="loading">
          <span class="material-symbols-outlined spinning">sync</span>
          搜索中...
        </div>

        <!-- Empty state -->
        <div v-else-if="!searchQuery && selectedTags.length === 0" class="empty-state">
          <span class="material-symbols-outlined">search</span>
          <p>输入关键词搜索所有对话</p>
        </div>

        <!-- No results -->
        <div v-else-if="activeTab === 'messages' && messageResults.length === 0" class="empty-state">
          <span class="material-symbols-outlined">search_off</span>
          <p>未找到匹配的消息</p>
        </div>

        <div v-else-if="activeTab === 'sessions' && sessionResults.length === 0" class="empty-state">
          <span class="material-symbols-outlined">search_off</span>
          <p>未找到匹配的会话</p>
        </div>

        <!-- Message results -->
        <template v-else-if="activeTab === 'messages'">
          <div
            v-for="result in messageResults"
            :key="result.message.id"
            class="result-item message-result"
            @click="handleSelectMessage(result)"
          >
            <div class="result-header">
              <span class="session-title">{{ result.session?.title || '未知会话' }}</span>
              <span class="result-date">{{ formatDate(result.message.createdAt) }}</span>
            </div>
            <div class="result-role">
              <span class="material-symbols-outlined">
                {{ result.message.role === 'user' ? 'person' : 'smart_toy' }}
              </span>
              {{ result.message.role === 'user' ? '用户' : 'AI' }}
            </div>
            <div
              class="result-snippet"
              v-html="highlightText(result.snippets[0] || '', searchQuery)"
            />
            <div v-if="result.session?.tags?.length" class="result-tags">
              <span v-for="tag in result.session.tags" :key="tag" class="tag">{{ tag }}</span>
            </div>
          </div>
        </template>

        <!-- Session results -->
        <template v-else>
          <div
            v-for="session in sessionResults"
            :key="session.id"
            class="result-item session-result"
            @click="handleSelectSession(session)"
          >
            <div class="result-header">
              <span class="session-title" v-html="highlightText(session.title, searchQuery)" />
              <span class="result-date">{{ formatDate(session.createdAt) }}</span>
            </div>
            <div class="session-meta">
              <span class="meta-item">
                <span class="material-symbols-outlined">chat</span>
                {{ session.messageCount }} 条消息
              </span>
              <span v-if="session.type === 'pdf_chat'" class="meta-item">
                <span class="material-symbols-outlined">picture_as_pdf</span>
                {{ session.filename || 'PDF' }}
              </span>
              <span v-if="session.archived" class="meta-item archived">
                <span class="material-symbols-outlined">archive</span>
                已归档
              </span>
              <span v-if="session.pinned" class="meta-item pinned">
                <span class="material-symbols-outlined">push_pin</span>
                已置顶
              </span>
            </div>
            <div v-if="session.summary" class="result-summary">
              {{ session.summary }}
            </div>
            <div v-if="session.tags?.length" class="result-tags">
              <span v-for="tag in session.tags" :key="tag" class="tag">{{ tag }}</span>
            </div>
          </div>
        </template>
      </div>

      <!-- Footer -->
      <div class="search-footer">
        <span class="hint">
          <kbd>Esc</kbd> 关闭
          <kbd>Enter</kbd> 选择
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.global-search-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 10vh;
  z-index: 1000;
  backdrop-filter: blur(2px);
}

.global-search {
  width: 100%;
  max-width: 640px;
  max-height: 70vh;
  background: var(--bg-card);
  border-radius: 12px;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.3);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* Header */
.search-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--c-border);
}

.search-input-wrapper {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-main);
  border-radius: 8px;
  padding: 8px 12px;
}

.search-icon {
  color: var(--c-text-muted);
  font-size: 20px;
}

.search-input-wrapper input {
  flex: 1;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 1rem;
  outline: none;
}

.search-input-wrapper input::placeholder {
  color: var(--c-text-muted);
}

.clear-btn,
.close-btn {
  width: 28px;
  height: 28px;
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

.clear-btn:hover,
.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.clear-btn .material-symbols-outlined,
.close-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Tabs */
.search-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--c-border);
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.tab:hover {
  background: var(--bg-main);
  color: var(--c-text-main);
}

.tab.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.tab .material-symbols-outlined {
  font-size: 18px;
}

.tab .count {
  font-size: 0.75rem;
  background: var(--c-primary);
  color: var(--bg-main);
  padding: 1px 6px;
  border-radius: 10px;
}

.tab-spacer {
  flex: 1;
}

.filter-toggle {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.filter-toggle:hover,
.filter-toggle.active {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.filter-toggle .material-symbols-outlined {
  font-size: 16px;
}

/* Filters */
.filters-panel {
  padding: 12px 16px;
  background: var(--bg-main);
  border-bottom: 1px solid var(--c-border);
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: flex-start;
}

.filter-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.filter-group > label {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-weight: 500;
}

.tags-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.tag-chip {
  padding: 4px 10px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  color: var(--c-text-main);
  font-size: 0.75rem;
  cursor: pointer;
  border-radius: 12px;
  transition: all 0.15s ease;
}

.tag-chip:hover {
  border-color: var(--c-primary);
}

.tag-chip.selected {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.date-inputs {
  display: flex;
  align-items: center;
  gap: 8px;
}

.date-inputs input {
  padding: 4px 8px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  color: var(--c-text-main);
  font-size: 0.8rem;
}

.date-inputs span {
  color: var(--c-text-muted);
  font-size: 0.8rem;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--c-text-main);
  cursor: pointer;
}

.clear-filters-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  margin-left: auto;
}

.clear-filters-btn:hover {
  color: var(--c-alert);
}

.clear-filters-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Results */
.search-results {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.loading,
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  color: var(--c-text-muted);
  gap: 12px;
}

.loading .material-symbols-outlined,
.empty-state .material-symbols-outlined {
  font-size: 40px;
  opacity: 0.5;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.result-item {
  padding: 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s ease;
  margin-bottom: 4px;
}

.result-item:hover {
  background: var(--bg-main);
}

.result-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.session-title {
  font-weight: 500;
  font-size: 0.9rem;
  color: var(--c-text-main);
}

.result-date {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.result-role {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
}

.result-role .material-symbols-outlined {
  font-size: 14px;
}

.result-snippet {
  font-size: 0.85rem;
  color: var(--c-text-main);
  line-height: 1.5;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.result-snippet :deep(mark) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  padding: 0 2px;
  border-radius: 2px;
}

.session-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 6px;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.meta-item .material-symbols-outlined {
  font-size: 14px;
}

.meta-item.archived {
  color: var(--c-warning);
}

.meta-item.pinned {
  color: var(--c-primary);
}

.result-summary {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 6px;
}

.tag {
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-size: 0.7rem;
  border-radius: 10px;
}

/* Footer */
.search-footer {
  padding: 8px 16px;
  border-top: 1px solid var(--c-border);
  display: flex;
  justify-content: flex-end;
}

.hint {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  display: flex;
  gap: 12px;
}

.hint kbd {
  padding: 2px 6px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  font-family: inherit;
  font-size: 0.7rem;
}
</style>
