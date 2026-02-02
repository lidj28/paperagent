<script setup lang="ts">
/**
 * Chat Panel - PDF Document Chat Interface
 * Using useChat composable with block-based message rendering
 */
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useChat, type ReasoningEffort, type ThinkingOptions } from '@/composables/useChat'
import { useAttachments } from '@/composables/useAttachments'
import { useProvidersStore } from '@/stores/providers'
import { clearMessages as clearMessagesApi, getSessionText } from '@/api/pdfChat'
import ModelSelector from '@/components/chat/ModelSelector.vue'
import AttachmentBar from '@/components/pdf-chat/chat/AttachmentBar.vue'
import BlockRenderer from '@/components/chat/blocks/BlockRenderer.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import MessageActions from '@/components/chat/message/MessageActions.vue'
import MessageEditor from '@/components/chat/message/MessageEditor.vue'
import MessageSearch from '@/components/chat/message/MessageSearch.vue'
import InputbarTools from '@/components/chat/InputbarTools.vue'
import type { Message } from '@/types/message'

const props = defineProps<{
  sessionId: string
  /** Prompt injected from external source (e.g. quick action toolbar) */
  pendingPrompt?: string | null
}>()

const emit = defineEmits<{
  promptConsumed: []
}>()

// Session ID as computed ref for useChat
const sessionIdRef = computed(() => props.sessionId)

// Initialize useChat composable
const {
  state,
  messages,
  canSend,
  tokenUsage,
  send,
  stop,
  retry,
  editMessage,
  deleteMessage,
  clearMessages: clearChatMessages,
  cleanup: cleanupChat,
} = useChat(sessionIdRef, {
  autoLoadMessages: true,
  enableWebSearch: true,
  enableKnowledge: true,
  enableTools: true,
  apiEndpoint: '/api/pdf-chat/sessions',
  useDirectAi: true,
})

const providersStore = useProvidersStore()

const inputText = ref('')
const messagesContainer = ref<HTMLDivElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const documentText = ref<string>('')
const documentTextLoading = ref(false)

// Message editing state
const editingMessageId = ref<string | null>(null)

// Search state
const showSearch = ref(false)

// Tool states for InputbarTools
const webSearchEnabled = ref(false)
const knowledgeEnabled = ref(false)
const thinkingEffort = ref<ReasoningEffort>('off')
const selectedKnowledgeBases = ref<string[]>([])

// Input height drag state
const inputHeight = ref(36)
const isDragging = ref(false)
const startY = ref(0)
const startHeight = ref(0)

// Command panel state
const showCommandPanel = ref(false)
const commandFilter = ref('')

const commands = [
  { name: 'summarize', label: '总结文档', icon: 'summarize' },
  { name: 'translate', label: '翻译', icon: 'translate' },
  { name: 'explain', label: '解释', icon: 'help' },
  { name: 'clear', label: '清空对话', icon: 'delete_sweep' },
]

const filteredCommands = computed(() => {
  if (!commandFilter.value) return commands
  const filter = commandFilter.value.toLowerCase()
  return commands.filter(cmd =>
    cmd.name.toLowerCase().includes(filter) ||
    cmd.label.toLowerCase().includes(filter)
  )
})

// Attachments
const {
  attachments,
  hasAttachments,
  addFiles,
  removeAttachment,
  clearAttachments: clearAtts,
  handlePaste,
} = useAttachments()

// Quick prompts
const quickPrompts = [
  { icon: 'summarize', text: 'Summarize this document' },
  { icon: 'help', text: 'What are the key findings?' },
  { icon: 'format_list_bulleted', text: 'List the main points' },
  { icon: 'psychology', text: 'Explain the methodology' },
]

// Initialize on mount
onMounted(async () => {
  providersStore.initialize()
  await loadDocumentText()
  scrollToBottom()
})

// Cleanup on unmount
onUnmounted(() => {
  cleanupChat()
})

// Watch for session changes
watch(() => props.sessionId, async () => {
  await loadDocumentText()
  scrollToBottom()
})

// Load document text for context
async function loadDocumentText() {
  if (!props.sessionId) return
  try {
    documentTextLoading.value = true
    const result = await getSessionText(props.sessionId)
    documentText.value = result.text
  } catch (e) {
    console.error('Failed to load document text:', e)
    documentText.value = ''
  } finally {
    documentTextLoading.value = false
  }
}

// Watch for injected prompts from quick actions
watch(() => props.pendingPrompt, (prompt) => {
  if (prompt && canSend.value) {
    inputText.value = prompt
    emit('promptConsumed')
    nextTick(() => handleSend())
  }
})

// Scroll to bottom when new messages arrive
watch(messages, () => {
  nextTick(() => scrollToBottom())
}, { deep: true })

function scrollToBottom() {
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
  }
}

// Scroll to specific message by ID
function scrollToMessage(messageId: string) {
  const messageEl = messagesContainer.value?.querySelector(`[data-message-id="${messageId}"]`)
  if (messageEl) {
    messageEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
    // Highlight effect
    messageEl.classList.add('highlight')
    setTimeout(() => messageEl.classList.remove('highlight'), 2000)
  }
}

// Format timestamp
function formatTime(timestamp?: string): string {
  if (!timestamp) return ''
  const date = new Date(timestamp)
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

// Check if message has blocks to render
function hasBlocks(msg: Message): boolean {
  return msg.blocks && msg.blocks.length > 0
}

// Group messages by date
const groupedMessages = computed(() => {
  const groups: { date: string; messages: Message[] }[] = []
  let currentDate = ''

  for (const msg of messages.value) {
    const msgDate = msg.createdAt
      ? new Date(msg.createdAt).toLocaleDateString('zh-CN', {
          year: 'numeric',
          month: 'long',
          day: 'numeric'
        })
      : '今天'

    if (msgDate !== currentDate) {
      currentDate = msgDate
      groups.push({ date: msgDate, messages: [msg] })
    } else if (groups.length > 0) {
      groups[groups.length - 1].messages.push(msg)
    }
  }
  return groups
})

async function handleSend() {
  const text = inputText.value.trim()
  if (!text || !canSend.value) return

  inputText.value = ''
  clearAtts()

  // Build document context for direct AI mode
  const pdfContext = documentText.value
    ? `<document>\n${documentText.value}\n</document>\n\nAnswer the user's question based on the document above.`
    : ''

  // Build thinking options from effort level
  const thinking: ThinkingOptions | undefined = thinkingEffort.value !== 'off'
    ? { enabled: true, effort: thinkingEffort.value }
    : undefined

  await send(text, {
    context: pdfContext,
    webSearch: webSearchEnabled.value,
    knowledge: knowledgeEnabled.value ? selectedKnowledgeBases.value : [],
    thinking
  })
}

function handleKeyDown(event: KeyboardEvent) {
  // Handle command panel navigation
  if (showCommandPanel.value) {
    if (event.key === 'Escape') {
      showCommandPanel.value = false
      inputText.value = ''
      return
    }
    if (event.key === 'Enter' && filteredCommands.value.length > 0) {
      event.preventDefault()
      selectCommand(filteredCommands.value[0])
      return
    }
  }

  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    handleSend()
  }
}

// Handle input for command detection
function handleInputChange(e: Event) {
  const target = e.target as HTMLTextAreaElement
  const value = target.value

  // Detect / command
  if (value.startsWith('/')) {
    showCommandPanel.value = true
    commandFilter.value = value.slice(1)
  } else {
    showCommandPanel.value = false
    commandFilter.value = ''
  }

  // Auto-resize textarea
  target.style.height = 'auto'
  target.style.height = Math.min(target.scrollHeight, inputHeight.value) + 'px'
}

// Select command from panel
function selectCommand(cmd: typeof commands[0]) {
  showCommandPanel.value = false
  inputText.value = ''

  if (cmd.name === 'clear') {
    handleClearMessages()
  } else {
    inputText.value = cmd.label
    nextTick(() => handleSend())
  }
}

// Drag handlers for input height
function startDrag(e: MouseEvent) {
  isDragging.value = true
  startY.value = e.clientY
  startHeight.value = inputHeight.value
  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
}

function onDrag(e: MouseEvent) {
  if (!isDragging.value) return
  const delta = startY.value - e.clientY
  inputHeight.value = Math.min(Math.max(startHeight.value + delta, 36), 200)
}

function stopDrag() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
}

async function handleInputPaste(event: ClipboardEvent) {
  const handled = await handlePaste(event)
  if (handled) {
    event.preventDefault()
  }
}

function triggerFileAttach() {
  fileInputRef.value?.click()
}

async function handleFileAttach(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files) {
    await addFiles(input.files)
  }
  input.value = ''
}

function handleQuickPrompt(prompt: string) {
  inputText.value = prompt
  handleSend()
}

// Copy message content
async function copyMessage(content: string) {
  try {
    await navigator.clipboard.writeText(content)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Clear all messages (via API and local)
async function handleClearMessages() {
  try {
    await clearMessagesApi(props.sessionId)
    clearChatMessages()
  } catch (e) {
    console.error('Failed to clear messages:', e)
  }
}

// Regenerate last response
function handleRegenerate() {
  retry()
}

// Start editing a message
function startEditing(messageId: string) {
  editingMessageId.value = messageId
}

// Cancel editing
function cancelEditing() {
  editingMessageId.value = null
}

// Save edited message and resend
async function saveAndResend(newContent: string) {
  const messageId = editingMessageId.value
  if (!messageId) return

  editingMessageId.value = null

  // Build document context for direct AI mode
  const pdfContext = documentText.value
    ? `<document>\n${documentText.value}\n</document>\n\nAnswer the user's question based on the document above.`
    : ''

  // Build thinking options from effort level
  const thinking: ThinkingOptions | undefined = thinkingEffort.value !== 'off'
    ? { enabled: true, effort: thinkingEffort.value }
    : undefined

  // Use useChat's editMessage function to handle the edit
  editMessage(messageId, newContent, {
    context: pdfContext,
    webSearch: webSearchEnabled.value,
    knowledge: knowledgeEnabled.value ? selectedKnowledgeBases.value : [],
    thinking
  })
}

// Delete a single message
function handleDeleteMessage(messageId: string) {
  // Delete the message and all subsequent messages
  deleteMessage(messageId, true)
}

// Format token usage for display
function formatUsage(usage: typeof tokenUsage.value): string {
  if (!usage) return ''
  return `${usage.totalTokens.toLocaleString()} tokens`
}
</script>

<template>
  <div class="chat-panel">
    <!-- Header -->
    <div class="chat-header">
      <ModelSelector :compact="true" :show-provider-name="false" />
      <div class="header-right">
        <span v-if="tokenUsage" class="token-usage" :title="`Prompt: ${tokenUsage.promptTokens}, Completion: ${tokenUsage.completionTokens}`">
          {{ formatUsage(tokenUsage) }}
        </span>
        <button class="header-btn" title="搜索消息" @click="showSearch = !showSearch">
          <span class="material-symbols-outlined">search</span>
        </button>
        <button class="header-btn" title="清空对话" @click="handleClearMessages">
          <span class="material-symbols-outlined">delete_sweep</span>
        </button>
      </div>
    </div>

    <!-- Message Search -->
    <MessageSearch
      v-if="showSearch"
      :messages="messages"
      @scroll-to="scrollToMessage"
      @close="showSearch = false"
    />

    <!-- Messages -->
    <div ref="messagesContainer" class="messages-container">
      <!-- Welcome message if no history -->
      <div v-if="messages.length === 0 && !state.isStreaming" class="welcome-section">
        <div class="welcome-icon">
          <span class="material-symbols-outlined">smart_toy</span>
        </div>
        <h3>Ask about this PDF</h3>
        <p class="text-muted">I can help you understand, summarize, and analyze the document.</p>

        <!-- Quick prompts -->
        <div class="quick-prompts">
          <button
            v-for="prompt in quickPrompts"
            :key="prompt.text"
            class="quick-prompt-btn"
            @click="handleQuickPrompt(prompt.text)"
          >
            <span class="material-symbols-outlined">{{ prompt.icon }}</span>
            {{ prompt.text }}
          </button>
        </div>
      </div>

      <!-- Message list grouped by date -->
      <template v-for="group in groupedMessages" :key="group.date">
        <div class="date-separator">
          <span>{{ group.date }}</span>
        </div>
        <div
          v-for="msg in group.messages"
          :key="msg.id"
          :data-message-id="msg.id"
          class="message"
          :class="[msg.role, { streaming: msg.status === 'streaming', editing: editingMessageId === msg.id }]"
        >
        <div class="message-avatar">
          <span class="material-symbols-outlined">
            {{ msg.role === 'user' ? 'person' : 'smart_toy' }}
          </span>
        </div>
        <div class="message-body">
          <div class="message-header">
            <span class="role-name">{{ msg.role === 'user' ? 'You' : 'AI' }}</span>
            <span class="message-time">{{ formatTime(msg.createdAt) }}</span>
            <span v-if="msg.status === 'streaming'" class="streaming-indicator">
              <span class="dot"></span>
              <span class="dot"></span>
              <span class="dot"></span>
            </span>
          </div>

          <!-- Editing mode -->
          <MessageEditor
            v-if="editingMessageId === msg.id && msg.role === 'user'"
            :content="msg.content"
            :message-id="msg.id"
            @save="saveAndResend"
            @cancel="cancelEditing"
          />

          <!-- Message content: use BlockRenderer for blocks, fallback to MarkdownRenderer -->
          <div v-else class="message-content" :class="{ 'markdown-body': msg.role === 'assistant' }">
            <template v-if="msg.role === 'assistant' && hasBlocks(msg)">
              <BlockRenderer
                v-for="block in msg.blocks"
                :key="block.id"
                :block="block"
                :is-streaming="msg.status === 'streaming'"
              />
            </template>
            <template v-else-if="msg.role === 'assistant'">
              <MarkdownRenderer
                :content="msg.content"
                :is-streaming="msg.status === 'streaming'"
              />
            </template>
            <template v-else>
              {{ msg.content }}
            </template>
          </div>

          <!-- Message actions (only show when not editing) -->
          <MessageActions
            v-if="editingMessageId !== msg.id"
            :message="msg"
            :is-last="msg.id === messages[messages.length - 1]?.id"
            :can-regenerate="msg.status !== 'streaming'"
            :is-streaming="state.isStreaming"
            @copy="copyMessage"
            @edit="startEditing"
            @delete="handleDeleteMessage"
            @regenerate="handleRegenerate"
          />
        </div>
      </div>
      </template>
    </div>

    <!-- Error display -->
    <div v-if="state.error" class="error-bar">
      <span class="material-symbols-outlined">error</span>
      {{ state.error }}
    </div>

    <!-- Input area -->
    <div class="input-area">
      <!-- Drag handle -->
      <div class="drag-handle" @mousedown="startDrag">
        <span class="material-symbols-outlined">drag_handle</span>
      </div>

      <!-- Tool buttons -->
      <InputbarTools
        v-model:web-search-enabled="webSearchEnabled"
        v-model:knowledge-enabled="knowledgeEnabled"
        v-model:thinking-effort="thinkingEffort"
        v-model:selected-knowledge-bases="selectedKnowledgeBases"
        :disabled="state.isStreaming"
      />

      <!-- Command panel -->
      <div v-if="showCommandPanel" class="command-panel">
        <div class="command-header">
          <span class="material-symbols-outlined">terminal</span>
          <span>快捷命令</span>
        </div>
        <div class="command-list">
          <button
            v-for="cmd in filteredCommands"
            :key="cmd.name"
            class="command-item"
            @click="selectCommand(cmd)"
          >
            <span class="material-symbols-outlined">{{ cmd.icon }}</span>
            <span class="command-label">{{ cmd.label }}</span>
            <span class="command-name">/{{ cmd.name }}</span>
          </button>
          <div v-if="filteredCommands.length === 0" class="command-empty">
            无匹配命令
          </div>
        </div>
      </div>

      <!-- Hidden file input for attachments -->
      <input
        ref="fileInputRef"
        type="file"
        multiple
        accept="image/*,.pdf,.txt,.md,.csv,.json,.py,.js,.ts,.yaml,.yml,.log"
        style="display: none;"
        @change="handleFileAttach"
      />

      <!-- Attachment bar -->
      <AttachmentBar
        :attachments="attachments"
        @remove="removeAttachment"
      />

      <div class="input-row">
        <button
          class="attach-btn"
          title="Attach file"
          :disabled="state.isStreaming"
          @click="triggerFileAttach"
        >
          <span class="material-symbols-outlined">attach_file</span>
        </button>
        <textarea
          v-model="inputText"
          placeholder="Ask about this PDF... (输入 / 查看命令)"
          :disabled="state.isStreaming"
          rows="1"
          :style="{ minHeight: inputHeight + 'px', maxHeight: inputHeight + 'px' }"
          @keydown="handleKeyDown"
          @paste="handleInputPaste"
          @input="handleInputChange"
        />
        <div class="input-actions">
          <button
            v-if="state.isStreaming"
            class="action-btn stop"
            title="Stop generating"
            @click="stop"
          >
            <span class="material-symbols-outlined">stop</span>
          </button>
          <button
            v-else
            class="action-btn send"
            :disabled="!inputText.trim() && !hasAttachments"
            title="Send message"
            @click="handleSend"
          >
            <span class="material-symbols-outlined">arrow_upward</span>
          </button>
        </div>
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
  background: var(--bg-main);
}

/* Header */
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: var(--border-base);
  background: var(--bg-panel);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.token-usage {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  padding: 2px 6px;
  background: var(--bg-main);
  border-radius: 4px;
}

.header-btn {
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

.header-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.header-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Messages container */
.messages-container {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

/* Date separator */
.date-separator {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 8px 0;
}

.date-separator span {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  background: var(--bg-panel);
  padding: 4px 12px;
  border-radius: 12px;
  border: 1px solid var(--c-border);
}

/* Welcome section */
.welcome-section {
  text-align: center;
  padding: 30px 20px;
}

.welcome-icon {
  width: 56px;
  height: 56px;
  margin: 0 auto 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 50%;
}

.welcome-icon .material-symbols-outlined {
  font-size: 28px;
  color: var(--c-primary);
}

.welcome-section h3 {
  margin: 0 0 8px;
  font-size: 1rem;
}

.welcome-section p {
  font-size: 0.85rem;
  margin-bottom: 20px;
}

/* Quick prompts */
.quick-prompts {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.quick-prompt-btn {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.15s ease;
  text-align: left;
}

.quick-prompt-btn:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.quick-prompt-btn .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary);
}

/* Message */
.message {
  display: flex;
  gap: 12px;
  transition: background 0.3s ease;
}

.message.highlight {
  background: var(--c-primary-dim);
  border-radius: 8px;
  padding: 8px;
  margin: -8px;
}

.message-avatar {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--bg-panel);
}

.message.user .message-avatar {
  background: var(--c-primary-dim);
}

.message.user .message-avatar .material-symbols-outlined {
  color: var(--c-primary);
}

.message-avatar .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.message-body {
  flex: 1;
  min-width: 0;
}

.message-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.role-name {
  font-size: 0.8rem;
  font-weight: 600;
}

.message-time {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.message-content {
  font-size: 0.9rem;
  line-height: 1.6;
  word-break: break-word;
}

.message.user .message-content {
  background: var(--bg-panel);
  padding: 10px 14px;
  border-radius: 12px;
  display: inline-block;
}

/* Message actions - now handled by MessageActions component */
.message:hover :deep(.message-actions) {
  opacity: 1;
}

/* Editing state */
.message.editing .message-body {
  width: 100%;
}

/* Streaming indicator */
.streaming-indicator {
  display: flex;
  gap: 3px;
  margin-left: 4px;
}

.streaming-indicator .dot {
  width: 4px;
  height: 4px;
  background: var(--c-primary);
  border-radius: 50%;
  animation: pulse 1.4s infinite ease-in-out;
}

.streaming-indicator .dot:nth-child(2) { animation-delay: 0.2s; }
.streaming-indicator .dot:nth-child(3) { animation-delay: 0.4s; }

@keyframes pulse {
  0%, 80%, 100% { opacity: 0.3; }
  40% { opacity: 1; }
}

/* Thinking state */
.thinking {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--c-text-muted);
}

/* Error bar */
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

/* Input area */
.input-area {
  border-top: var(--border-base);
  display: flex;
  flex-direction: column;
  background: var(--bg-panel);
}

.input-row {
  display: flex;
  gap: 6px;
  align-items: flex-end;
  padding: 10px 12px;
}

.attach-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 50%;
  transition: all 0.15s ease;
  flex-shrink: 0;
}

.attach-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.attach-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.attach-btn .material-symbols-outlined {
  font-size: 18px;
}

.input-row textarea {
  flex: 1;
  min-height: 36px;
  max-height: 120px;
  padding: 8px 14px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 18px;
  color: var(--c-text-main);
  font-size: 0.875rem;
  font-family: inherit;
  resize: none;
  outline: none;
  transition: border-color 0.15s ease;
  overflow-y: auto;
}

.input-row textarea:focus {
  border-color: var(--c-primary);
}

.input-row textarea:disabled {
  opacity: 0.5;
}

.input-actions {
  display: flex;
  align-items: center;
}

.action-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary);
  border: none;
  border-radius: 50%;
  color: var(--bg-main);
  cursor: pointer;
  transition: all 0.15s ease;
}

.action-btn:hover:not(:disabled) {
  transform: scale(1.05);
}

.action-btn:disabled {
  background: var(--c-text-muted);
  opacity: 0.4;
  cursor: not-allowed;
}

.action-btn.stop {
  background: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Markdown body wrapper for assistant messages */
.markdown-body {
  font-size: 0.9rem;
  line-height: 1.6;
}

/* Drag handle */
.drag-handle {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 16px;
  cursor: ns-resize;
  color: var(--c-text-muted);
  opacity: 0.5;
  transition: opacity 0.2s ease;
}

.drag-handle:hover {
  opacity: 1;
}

.drag-handle .material-symbols-outlined {
  font-size: 16px;
}

/* Command panel */
.command-panel {
  position: absolute;
  bottom: 100%;
  left: 12px;
  right: 12px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 8px;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 100;
}

.command-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--c-text-muted);
}

.command-header .material-symbols-outlined {
  font-size: 16px;
}

.command-list {
  max-height: 200px;
  overflow-y: auto;
}

.command-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  text-align: left;
  transition: background 0.15s ease;
}

.command-item:hover {
  background: var(--c-primary-dim);
}

.command-item .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary);
}

.command-label {
  flex: 1;
}

.command-name {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-family: 'Fira Code', monospace;
}

.command-empty {
  padding: 16px;
  text-align: center;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

/* Input area positioning for command panel */
.input-area {
  position: relative;
}
</style>
