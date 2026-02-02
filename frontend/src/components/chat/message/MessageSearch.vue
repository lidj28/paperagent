<script setup lang="ts">
/**
 * Message Search Component
 * Search and navigate through chat messages
 */
import { ref, computed, watch, nextTick } from 'vue'
import type { Message } from '@/types/message'

const props = defineProps<{
  messages: Message[]
}>()

const emit = defineEmits<{
  scrollTo: [messageId: string]
  close: []
}>()

const searchQuery = ref('')
const currentIndex = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)

// Find matching messages
const matches = computed(() => {
  if (!searchQuery.value.trim()) return []
  const query = searchQuery.value.toLowerCase()
  return props.messages
    .filter(m => m.content.toLowerCase().includes(query))
    .map(m => m.id)
})

// Navigate to next match
function next() {
  if (matches.value.length === 0) return
  currentIndex.value = (currentIndex.value + 1) % matches.value.length
  emit('scrollTo', matches.value[currentIndex.value])
}

// Navigate to previous match
function prev() {
  if (matches.value.length === 0) return
  currentIndex.value = (currentIndex.value - 1 + matches.value.length) % matches.value.length
  emit('scrollTo', matches.value[currentIndex.value])
}

// Reset index and scroll to first match when query changes
watch(searchQuery, () => {
  currentIndex.value = 0
  if (matches.value.length > 0) {
    emit('scrollTo', matches.value[0])
  }
})

// Focus input on mount
nextTick(() => {
  inputRef.value?.focus()
})
</script>

<template>
  <div class="message-search">
    <div class="search-icon">
      <span class="material-symbols-outlined">search</span>
    </div>
    <input
      ref="inputRef"
      v-model="searchQuery"
      type="text"
      placeholder="搜索消息..."
      @keydown.enter.prevent="next"
      @keydown.escape="emit('close')"
      @keydown.up.prevent="prev"
      @keydown.down.prevent="next"
    />
    <span v-if="searchQuery && matches.length > 0" class="match-count">
      {{ currentIndex + 1 }} / {{ matches.length }}
    </span>
    <span v-else-if="searchQuery && matches.length === 0" class="no-match">
      无匹配
    </span>
    <div class="search-actions">
      <button
        class="nav-btn"
        title="上一个 (↑)"
        :disabled="matches.length === 0"
        @click="prev"
      >
        <span class="material-symbols-outlined">keyboard_arrow_up</span>
      </button>
      <button
        class="nav-btn"
        title="下一个 (↓)"
        :disabled="matches.length === 0"
        @click="next"
      >
        <span class="material-symbols-outlined">keyboard_arrow_down</span>
      </button>
      <button
        class="close-btn"
        title="关闭 (Esc)"
        @click="emit('close')"
      >
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.message-search {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-panel);
  border-bottom: 1px solid var(--c-border);
}

.search-icon {
  color: var(--c-text-muted);
}

.search-icon .material-symbols-outlined {
  font-size: 20px;
}

input {
  flex: 1;
  min-width: 0;
  padding: 6px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
  transition: border-color 0.15s ease;
}

input:focus {
  border-color: var(--c-primary);
}

input::placeholder {
  color: var(--c-text-muted);
}

.match-count {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  white-space: nowrap;
}

.no-match {
  font-size: 0.75rem;
  color: var(--c-alert);
  white-space: nowrap;
}

.search-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.nav-btn,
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

.nav-btn:hover:not(:disabled),
.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.nav-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.nav-btn .material-symbols-outlined,
.close-btn .material-symbols-outlined {
  font-size: 18px;
}
</style>
