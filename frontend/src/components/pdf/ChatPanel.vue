<script setup lang="ts">
import { ref, computed, onMounted, nextTick, watch } from 'vue'
import { useSSEChat } from '@/composables/useSSEChat'
import { useGlobalPdfSelection } from '@/composables/usePdfSelection'
import type { SelectionContext } from '@/api/pdfChat'

const props = defineProps<{
  sessionId: string
}>()

const sessionIdRef = computed(() => props.sessionId)
const { isStreaming, currentResponse, error, messages, sendMessage, cancelStream, loadMessages } = useSSEChat(sessionIdRef)

// 选区管理
const {
  activeSelections,
  selectionContext,
  selectionSummary,
  hasActiveSelection,
  clearActiveSelections,
  removeSelection,
} = useGlobalPdfSelection()

const inputText = ref('')
const messagesContainer = ref<HTMLDivElement | null>(null)

// Load message history on mount
onMounted(async () => {
  await loadMessages()
  scrollToBottom()
})

// Watch for session changes
watch(() => props.sessionId, async () => {
  await loadMessages()
  scrollToBottom()
})

// Scroll to bottom when new messages arrive
watch(messages, () => {
  nextTick(() => scrollToBottom())
}, { deep: true })

watch(currentResponse, () => {
  nextTick(() => scrollToBottom())
})

function scrollToBottom() {
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
  }
}

async function handleSend() {
  const text = inputText.value.trim()
  if (!text || isStreaming.value) return

  inputText.value = ''

  // 获取选区上下文并转换为后端期望的格式
  let selection: SelectionContext | undefined
  if (selectionContext.value) {
    selection = selectionContext.value as SelectionContext
  }

  // 发送消息（带选区上下文）
  await sendMessage(text, selection)

  // 发送后清除选区
  clearActiveSelections()
}

function handleKeyDown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    handleSend()
  }
}

function handleClearSelection() {
  clearActiveSelections()
}

function handleRemoveSelection(id: string) {
  removeSelection(id)
}

// 格式化页码显示
function formatPages(pages: number[]): string {
  if (pages.length === 0) return ''
  if (pages.length === 1) return `Page ${pages[0]}`
  return `Pages ${pages.join(', ')}`
}
</script>

<template>
  <div class="chat-panel">
    <!-- Messages -->
    <div ref="messagesContainer" class="messages-container">
      <!-- Welcome message if no history -->
      <div v-if="messages.length === 0" class="welcome-message">
        <span class="material-symbols-outlined text-cyan" style="font-size: 32px;">chat</span>
        <p style="margin-top: 12px;">Ask questions about this PDF</p>
        <p class="text-muted" style="font-size: 0.8rem;">Select text in the PDF to ask context-aware questions</p>
      </div>

      <!-- Message list -->
      <div
        v-for="msg in messages"
        :key="msg.id"
        class="message"
        :class="msg.role"
      >
        <div class="message-header">
          <span class="role-label">{{ msg.role === 'user' ? 'YOU' : 'AI' }}</span>
        </div>
        <div class="message-content">{{ msg.content }}</div>
      </div>

      <!-- Streaming response -->
      <div v-if="isStreaming && currentResponse" class="message assistant streaming">
        <div class="message-header">
          <span class="role-label">AI</span>
          <span class="streaming-indicator">
            <span class="dot"></span>
            <span class="dot"></span>
            <span class="dot"></span>
          </span>
        </div>
        <div class="message-content">{{ currentResponse }}</div>
      </div>

      <!-- Loading indicator -->
      <div v-if="isStreaming && !currentResponse" class="message assistant loading">
        <div class="message-header">
          <span class="role-label">AI</span>
        </div>
        <div class="message-content">
          <span class="material-symbols-outlined spinning" style="font-size: 16px;">sync</span>
          Thinking...
        </div>
      </div>
    </div>

    <!-- Error display -->
    <div v-if="error" class="error-bar">
      <span class="material-symbols-outlined">error</span>
      {{ error }}
    </div>

    <!-- Selection Summary -->
    <div v-if="hasActiveSelection && selectionSummary" class="selection-summary">
      <div class="selection-header">
        <span class="material-symbols-outlined">format_quote</span>
        <span class="selection-title">{{ selectionSummary.count }} selection{{ selectionSummary.count > 1 ? 's' : '' }}</span>
        <span class="selection-meta">{{ selectionSummary.totalChars }} chars · {{ formatPages(selectionSummary.pages) }}</span>
        <button class="clear-btn" title="Clear all selections" @click="handleClearSelection">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>
      <div class="selection-preview">{{ selectionSummary.preview }}</div>

      <!-- Individual selections (if multiple) -->
      <div v-if="activeSelections.length > 1" class="selection-list">
        <div
          v-for="sel in activeSelections"
          :key="sel.id"
          class="selection-item"
        >
          <span class="selection-item-text">{{ sel.text.slice(0, 50) }}{{ sel.text.length > 50 ? '...' : '' }}</span>
          <button class="remove-btn" title="Remove" @click="handleRemoveSelection(sel.id)">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Input area -->
    <div class="input-area">
      <textarea
        v-model="inputText"
        :placeholder="hasActiveSelection ? 'Ask about the selected text...' : 'Ask about this PDF...'"
        :disabled="isStreaming"
        @keydown="handleKeyDown"
      />
      <div class="input-actions">
        <button
          v-if="isStreaming"
          class="action-btn stop"
          title="Stop"
          @click="cancelStream"
        >
          <span class="material-symbols-outlined">stop</span>
        </button>
        <button
          v-else
          class="action-btn send"
          :disabled="!inputText.trim()"
          title="Send"
          @click="handleSend"
        >
          <span class="material-symbols-outlined">send</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chat-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.messages-container {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.welcome-message {
  text-align: center;
  padding: 40px 20px;
  color: var(--c-text-muted);
}

.message {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.message.user {
  align-items: flex-end;
}

.message.user .message-content {
  background: var(--c-primary-dim);
  border-radius: 12px 12px 4px 12px;
}

.message.assistant .message-content {
  background: var(--bg-panel-hover);
  border-radius: 12px 12px 12px 4px;
}

.message-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 4px;
}

.role-label {
  font-size: 0.65rem;
  text-transform: uppercase;
  color: var(--c-text-muted);
  letter-spacing: 0.5px;
}

.message-content {
  padding: 10px 14px;
  font-size: 0.9rem;
  line-height: 1.5;
  max-width: 90%;
  white-space: pre-wrap;
  word-break: break-word;
}

.message.loading .message-content {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--c-text-muted);
}

.streaming-indicator {
  display: flex;
  gap: 3px;
}

.streaming-indicator .dot {
  width: 4px;
  height: 4px;
  background: var(--c-primary);
  border-radius: 50%;
  animation: pulse 1.4s infinite ease-in-out;
}

.streaming-indicator .dot:nth-child(2) {
  animation-delay: 0.2s;
}

.streaming-indicator .dot:nth-child(3) {
  animation-delay: 0.4s;
}

@keyframes pulse {
  0%, 80%, 100% { opacity: 0.3; }
  40% { opacity: 1; }
}

.error-bar {
  padding: 8px 16px;
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
  font-size: 0.85rem;
  display: flex;
  align-items: center;
  gap: 8px;
}

.error-bar .material-symbols-outlined {
  font-size: 18px;
}

/* Selection Summary */
.selection-summary {
  padding: 10px 16px;
  background: var(--c-primary-dim);
  border-top: 1px solid var(--c-primary);
  border-bottom: 1px solid var(--c-primary);
}

.selection-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.selection-header .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-primary);
}

.selection-title {
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--c-primary);
}

.selection-meta {
  flex: 1;
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.clear-btn {
  width: 20px;
  height: 20px;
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

.clear-btn:hover {
  background: rgba(255, 255, 255, 0.1);
  color: var(--c-text-main);
}

.clear-btn .material-symbols-outlined {
  font-size: 14px;
}

.selection-preview {
  font-size: 0.8rem;
  color: var(--c-text-main);
  line-height: 1.4;
  padding: 6px 8px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 4px;
  max-height: 60px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.selection-list {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.selection-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  background: rgba(0, 0, 0, 0.15);
  border-radius: 4px;
  font-size: 0.75rem;
}

.selection-item-text {
  flex: 1;
  color: var(--c-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.remove-btn {
  width: 16px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 3px;
  opacity: 0.6;
  transition: all 0.15s ease;
}

.remove-btn:hover {
  opacity: 1;
  background: rgba(255, 62, 62, 0.2);
  color: var(--c-alert);
}

.remove-btn .material-symbols-outlined {
  font-size: 12px;
}

.input-area {
  padding: 12px 16px;
  border-top: var(--border-base);
  display: flex;
  gap: 8px;
}

.input-area textarea {
  flex: 1;
  min-height: 40px;
  max-height: 120px;
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  font-family: inherit;
  resize: none;
  outline: none;
  transition: border-color 0.15s ease;
}

.input-area textarea:focus {
  border-color: var(--c-primary);
}

.input-area textarea:disabled {
  opacity: 0.5;
}

.input-actions {
  display: flex;
  align-items: flex-end;
}

.action-btn {
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: var(--bg-main);
  cursor: pointer;
  transition: all 0.15s ease;
}

.action-btn:hover:not(:disabled) {
  transform: scale(1.05);
}

.action-btn:disabled {
  background: var(--c-text-muted);
  opacity: 0.5;
  cursor: not-allowed;
}

.action-btn.stop {
  background: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 20px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
