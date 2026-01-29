<script setup lang="ts">
import { ref, computed, onMounted, nextTick, watch } from 'vue'
import { useSSEChat } from '@/composables/useSSEChat'
import { useAttachments } from '@/composables/useAttachments'
import { useProvidersStore } from '@/stores/providers'
import { clearMessages as clearMessagesApi } from '@/api/pdfChat'
import ModelSelector from '@/components/chat/ModelSelector.vue'
import AttachmentBar from '@/components/pdf-chat/chat/AttachmentBar.vue'
import { marked } from 'marked'
import hljs from 'highlight.js'

// Configure marked with highlight.js
marked.setOptions({
  highlight: (code, lang) => {
    if (lang && hljs.getLanguage(lang)) {
      return hljs.highlight(code, { language: lang }).value
    }
    return hljs.highlightAuto(code).value
  },
  breaks: true,
  gfm: true,
})

const props = defineProps<{
  sessionId: string
  /** Prompt injected from external source (e.g. quick action toolbar) */
  pendingPrompt?: string | null
}>()

const emit = defineEmits<{
  promptConsumed: []
}>()

const sessionIdRef = computed(() => props.sessionId)
const { isStreaming, currentResponse, error, messages, sendMessage, cancelStream, loadMessages } = useSSEChat(sessionIdRef)
const providersStore = useProvidersStore()

const inputText = ref('')
const messagesContainer = ref<HTMLDivElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)

// Attachments
const {
  attachments,
  hasAttachments,
  addFile,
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

// Load message history on mount
onMounted(async () => {
  providersStore.initialize()
  await loadMessages()
  scrollToBottom()
})

// Watch for session changes
watch(() => props.sessionId, async () => {
  await loadMessages()
  scrollToBottom()
})

// Watch for injected prompts from quick actions
watch(() => props.pendingPrompt, (prompt) => {
  if (prompt && !isStreaming.value) {
    inputText.value = prompt
    emit('promptConsumed')
    nextTick(() => handleSend())
  }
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

// Render markdown to HTML
function renderMarkdown(content: string): string {
  return marked.parse(content) as string
}

// Format timestamp
function formatTime(timestamp?: string): string {
  if (!timestamp) return ''
  const date = new Date(timestamp)
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

async function handleSend() {
  const text = inputText.value.trim()
  if (!text || isStreaming.value) return

  inputText.value = ''
  clearAtts()
  await sendMessage(text)
}

function handleKeyDown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    handleSend()
  }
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

// Copy code block
async function copyCode(event: Event) {
  const button = event.target as HTMLElement
  const pre = button.closest('pre')
  const code = pre?.querySelector('code')
  if (code) {
    await navigator.clipboard.writeText(code.textContent || '')
    button.textContent = 'Copied!'
    setTimeout(() => {
      button.textContent = 'Copy'
    }, 2000)
  }
}

// Clear all messages
async function clearMessages() {
  try {
    await clearMessagesApi(props.sessionId)
    messages.value = []
  } catch (e) {
    console.error('Failed to clear messages:', e)
  }
}

// Regenerate last response
async function regenerateResponse() {
  if (messages.value.length < 2) return
  // Find last user message
  const lastUserMsg = [...messages.value].reverse().find(m => m.role === 'user')
  if (lastUserMsg) {
    // Remove last assistant message
    const lastAssistantIdx = messages.value.findLastIndex(m => m.role === 'assistant')
    if (lastAssistantIdx > -1) {
      messages.value.splice(lastAssistantIdx, 1)
    }
    await sendMessage(lastUserMsg.content)
  }
}

// Add copy buttons to code blocks after render
function addCopyButtons() {
  nextTick(() => {
    const container = messagesContainer.value
    if (!container) return
    container.querySelectorAll('pre:not(.has-copy-btn)').forEach(pre => {
      pre.classList.add('has-copy-btn')
      const btn = document.createElement('button')
      btn.className = 'code-copy-btn'
      btn.textContent = 'Copy'
      btn.onclick = copyCode
      pre.appendChild(btn)
    })
  })
}

watch(messages, addCopyButtons, { deep: true })
watch(currentResponse, addCopyButtons)
</script>

<template>
  <div class="chat-panel">
    <!-- Header -->
    <div class="chat-header">
      <ModelSelector :compact="true" :show-provider-name="false" />
      <button class="header-btn" title="清空对话" @click="clearMessages">
        <span class="material-symbols-outlined">delete_sweep</span>
      </button>
    </div>

    <!-- Messages -->
    <div ref="messagesContainer" class="messages-container">
      <!-- Welcome message if no history -->
      <div v-if="messages.length === 0 && !isStreaming" class="welcome-section">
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

      <!-- Message list -->
      <div
        v-for="msg in messages"
        :key="msg.id"
        class="message"
        :class="msg.role"
      >
        <div class="message-avatar">
          <span class="material-symbols-outlined">
            {{ msg.role === 'user' ? 'person' : 'smart_toy' }}
          </span>
        </div>
        <div class="message-body">
          <div class="message-header">
            <span class="role-name">{{ msg.role === 'user' ? 'You' : 'AI' }}</span>
            <span class="message-time">{{ formatTime(msg.timestamp) }}</span>
          </div>
          <div
            v-if="msg.role === 'assistant'"
            class="message-content markdown-body"
            v-html="renderMarkdown(msg.content)"
          ></div>
          <div v-else class="message-content">{{ msg.content }}</div>
          <div class="message-actions">
            <button class="msg-action-btn" title="Copy" @click="copyMessage(msg.content)">
              <span class="material-symbols-outlined">content_copy</span>
            </button>
            <button
              v-if="msg.role === 'assistant' && msg === messages[messages.length - 1]"
              class="msg-action-btn"
              title="Regenerate"
              @click="regenerateResponse"
            >
              <span class="material-symbols-outlined">refresh</span>
            </button>
          </div>
        </div>
      </div>

      <!-- Streaming response -->
      <div v-if="isStreaming && currentResponse" class="message assistant streaming">
        <div class="message-avatar">
          <span class="material-symbols-outlined">smart_toy</span>
        </div>
        <div class="message-body">
          <div class="message-header">
            <span class="role-name">AI</span>
            <span class="streaming-indicator">
              <span class="dot"></span>
              <span class="dot"></span>
              <span class="dot"></span>
            </span>
          </div>
          <div class="message-content markdown-body" v-html="renderMarkdown(currentResponse)"></div>
        </div>
      </div>

      <!-- Loading indicator -->
      <div v-if="isStreaming && !currentResponse" class="message assistant loading">
        <div class="message-avatar">
          <span class="material-symbols-outlined">smart_toy</span>
        </div>
        <div class="message-body">
          <div class="message-header">
            <span class="role-name">AI</span>
          </div>
          <div class="message-content thinking">
            <span class="material-symbols-outlined spinning">sync</span>
            Thinking...
          </div>
        </div>
      </div>
    </div>

    <!-- Error display -->
    <div v-if="error" class="error-bar">
      <span class="material-symbols-outlined">error</span>
      {{ error }}
    </div>

    <!-- Input area -->
    <div class="input-area">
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
          :disabled="isStreaming"
          @click="triggerFileAttach"
        >
          <span class="material-symbols-outlined">attach_file</span>
        </button>
        <textarea
          v-model="inputText"
          placeholder="Ask a question about this PDF..."
          :disabled="isStreaming"
          rows="1"
          @keydown="handleKeyDown"
          @paste="handleInputPaste"
          @input="(e) => { const t = e.target as HTMLTextAreaElement; t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 120) + 'px' }"
        />
        <div class="input-actions">
          <button
            v-if="isStreaming"
            class="action-btn stop"
            title="Stop generating"
            @click="cancelStream"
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

/* Message actions */
.message-actions {
  display: flex;
  gap: 4px;
  margin-top: 6px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.message:hover .message-actions {
  opacity: 1;
}

.msg-action-btn {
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

.msg-action-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.msg-action-btn .material-symbols-outlined {
  font-size: 16px;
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
  gap: 8px;
  align-items: flex-end;
  padding: 12px;
}

.attach-btn {
  width: 36px;
  height: 36px;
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
  font-size: 20px;
}

.input-row textarea {
  flex: 1;
  min-height: 40px;
  max-height: 120px;
  padding: 10px 14px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 20px;
  color: var(--c-text-main);
  font-size: 0.9rem;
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
  width: 36px;
  height: 36px;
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
  font-size: 20px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Markdown styles */
.markdown-body {
  font-size: 0.9rem;
  line-height: 1.6;
}

.markdown-body :deep(p) {
  margin: 0 0 12px;
}

.markdown-body :deep(p:last-child) {
  margin-bottom: 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 0 0 12px;
  padding-left: 20px;
}

.markdown-body :deep(li) {
  margin-bottom: 4px;
}

.markdown-body :deep(code) {
  background: var(--bg-panel);
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.85em;
  font-family: 'Fira Code', monospace;
}

.markdown-body :deep(pre) {
  position: relative;
  background: #1e1e1e;
  padding: 14px;
  border-radius: 8px;
  overflow-x: auto;
  margin: 12px 0;
}

.markdown-body :deep(pre code) {
  background: transparent;
  padding: 0;
  font-size: 0.85rem;
  line-height: 1.5;
}

.markdown-body :deep(blockquote) {
  border-left: 3px solid var(--c-primary);
  margin: 12px 0;
  padding-left: 12px;
  color: var(--c-text-muted);
}

.markdown-body :deep(table) {
  width: 100%;
  border-collapse: collapse;
  margin: 12px 0;
}

.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: var(--border-base);
  padding: 8px 12px;
  text-align: left;
}

.markdown-body :deep(th) {
  background: var(--bg-panel);
}

/* Code copy button */
:deep(.code-copy-btn) {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 4px 8px;
  background: rgba(255, 255, 255, 0.1);
  border: none;
  border-radius: 4px;
  color: #aaa;
  font-size: 0.7rem;
  cursor: pointer;
  opacity: 0;
  transition: all 0.15s ease;
}

:deep(pre:hover .code-copy-btn) {
  opacity: 1;
}

:deep(.code-copy-btn:hover) {
  background: rgba(255, 255, 255, 0.2);
  color: #fff;
}
</style>
