<script setup lang="ts">
/**
 * Chat Panel - PDF Document Chat Interface
 * Uses backend SSE streaming with block-based message rendering
 * Supports multiple conversation threads per PDF document
 */
import { ref, computed, onMounted, onUnmounted, nextTick, watch, shallowRef, toRef } from 'vue'
import type { ReasoningEffort } from '@/services/ai'
import { useAttachments } from '@/composables/useAttachments'
import { usePdfChatSystemPrompt } from '@/composables/usePdfChatSystemPrompt'
import { useProvidersStore } from '@/stores/providers'
import { useMessagesStore } from '@/stores/messages'
import { useSettingsStore } from '@/stores/settings'
import {
  getSessionText,
  getSession,
  getThreads,
  createThread,
  getThreadMessages,
  clearThreadMessages,
  deleteMessage,
  updateMessageBlocks,
  streamChat,
  type ThreadInfo,
} from '@/api/pdfChat'
import * as mcpApi from '@/api/mcp'
import ModelSelector from '@/components/chat/ModelSelector.vue'
import SkillSelector from '@/components/skills/SkillSelector.vue'
import AssistantSelector from '@/components/assistant/AssistantSelector.vue'
import VariableInputDialog from '@/components/skills/VariableInputDialog.vue'
import { useSkillsStore } from '@/stores/skills'
import AttachmentBar from '@/components/pdf-chat/chat/AttachmentBar.vue'
import BlockRenderer from '@/components/chat/blocks/BlockRenderer.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import MessageActions from '@/components/chat/message/MessageActions.vue'
import MessageEditor from '@/components/chat/message/MessageEditor.vue'
import InputbarTools from '@/components/chat/InputbarTools.vue'
import ExportDialog from '@/components/chat/ExportDialog.vue'
import ThreadList from '@/components/pdf-chat/chat/ThreadList.vue'
import ToolApprovalDialog from '@/components/mcp/ToolApprovalDialog.vue'
import type { Message, ToolCallBlock, MessageBlock, ThinkingBlock } from '@/types/message'
import { MessageBlockType } from '@/types/message'

import type { SelectionContext } from '@/api/pdfChat'
import { fetchRegionImageBase64 } from '@/api/pdfChat'

/**
 * Reconstruct proper MessageBlock objects from raw JSON loaded from DB.
 * Ensures thinking blocks have correct structure for ThinkingBlock.vue rendering.
 */
function reconstructBlocks(rawBlocks: any[]): MessageBlock[] {
  if (!rawBlocks?.length) return []
  return rawBlocks.map(b => {
    if (b.type === MessageBlockType.THINKING || b.type === 'thinking') {
      return {
        id: b.id || crypto.randomUUID(),
        type: MessageBlockType.THINKING,
        content: b.content || '',
        duration: b.duration,
        collapsed: b.collapsed ?? true,
        status: 'complete',
        createdAt: b.createdAt || Date.now(),
      } as ThinkingBlock
    }
    // Tool call and other blocks — pass through as-is
    return {
      ...b,
      status: b.status || 'complete',
    } as MessageBlock
  })
}

const props = defineProps<{
  sessionId: string
  /** Prompt injected from external source (e.g. quick action toolbar) */
  pendingPrompt?: string | null
  /** Selection contexts from PDF viewer (quoted texts, supports multiple) */
  selectionContexts?: SelectionContext[]
  /** Whether history highlights are currently shown */
  showHistoryHighlights?: boolean
}>()

const emit = defineEmits<{
  promptConsumed: []
  removeSelection: [index: number]
  clearSelections: []
  updateSelection: [index: number, text: string]
  locateSelection: [context: SelectionContext]
  toggleHistoryHighlights: []
  addQuote: [context: SelectionContext]
}>()

// Thread management state
const threads = ref<ThreadInfo[]>([])
const currentThreadId = ref<string | null>(null)
const showThreadSidebar = ref(false)
const threadsLoading = ref(false)

const providersStore = useProvidersStore()
const messagesStore = useMessagesStore()
const settingsStore = useSettingsStore()
const skillsStore = useSkillsStore()
const { systemPrompt } = usePdfChatSystemPrompt(toRef(props, 'sessionId'))

// Skill selection state
const selectedSkillId = ref<string | null>(null)
const selectedSkill = computed(() =>
  selectedSkillId.value
    ? skillsStore.getSkill(selectedSkillId.value) ?? null
    : null
)

// Assistant selection state (persistent role with memory)
const selectedAssistantId = ref<string | null>(null)
// Prompt variable values (for {{variable}} substitution)
const skillVariableValues = ref<Record<string, string>>({})
const showVariablePanel = ref(false)

// --- Header overflow menu ---
const headerLeftRef = ref<HTMLElement | null>(null)
const headerCompact = ref(false)
const showOverflowMenu = ref(false)
const overflowBtnRef = ref<HTMLElement | null>(null)
const overflowMenuStyle = ref<Record<string, string>>({})
let _headerRO: ResizeObserver | null = null

function updateHeaderCompact() {
  if (!headerLeftRef.value) return
  headerCompact.value = headerLeftRef.value.offsetWidth < 280
}

function openOverflowMenu() {
  if (!overflowBtnRef.value) return
  const rect = overflowBtnRef.value.getBoundingClientRect()
  const menuW = 220
  let left = rect.left
  if (left + menuW > window.innerWidth - 8) left = window.innerWidth - 8 - menuW
  overflowMenuStyle.value = {
    position: 'fixed',
    top: `${rect.bottom + 6}px`,
    left: `${left}px`,
    width: `${menuW}px`,
  }
  showOverflowMenu.value = !showOverflowMenu.value
}

function onOverflowOutsideClick(e: MouseEvent) {
  if (!showOverflowMenu.value) return
  const t = e.target as HTMLElement
  if (overflowBtnRef.value?.contains(t)) return
  const panel = document.querySelector('.header-overflow-dropdown')
  if (panel?.contains(t)) return
  showOverflowMenu.value = false
}

// Whether the active skill has variables
const hasSkillVariables = computed(() =>
  selectedSkill.value?.promptVariables && selectedSkill.value.promptVariables.length > 0
)

// When skill changes, load default variable values
watch(selectedSkillId, (newId) => {
  if (newId) {
    skillVariableValues.value = skillsStore.getDefaultVariables(newId)
    // Auto-show the panel if the new skill has variables
    const skill = skillsStore.getSkill(newId)
    showVariablePanel.value = !!(skill?.promptVariables?.length)
  } else {
    skillVariableValues.value = {}
    showVariablePanel.value = false
  }
})

// Effective system prompt: skill prompt (with variable substitution) overrides per-session prompt
const effectiveSystemPrompt = computed(() => {
  if (selectedSkill.value) {
    return skillsStore.buildSystemPrompt(selectedSkill.value.id, skillVariableValues.value)
  }
  return systemPrompt.value
})

// Effective knowledge base IDs: skill bindings + user manual selection (deduplicated)
const effectiveKnowledgeBaseIds = computed(() => {
  const skillKBs = selectedSkill.value?.knowledgeBaseIds ?? []
  const userKBs = knowledgeEnabled.value ? selectedKnowledgeBases.value : []
  const merged = [...new Set([...skillKBs, ...userKBs])]
  return merged.length > 0 ? merged : undefined
})

// Effective MCP mode: skill overrides user toggle
const effectiveMcpMode = computed(() =>
  selectedSkill.value?.mcpMode && selectedSkill.value.mcpMode !== 'off'
    ? selectedSkill.value.mcpMode
    : mcpMode.value
)

// Effective MCP servers: skill binding or user selection
const effectiveMcpServers = computed(() => {
  if (selectedSkill.value?.mcpServerIds?.length) {
    return selectedSkill.value.mcpServerIds
  }
  return effectiveMcpMode.value === 'manual' ? selectedMcpServers.value : undefined
})

// Effective context count: skill overrides assistant
const effectiveContextCount = computed(() =>
  selectedSkill.value?.maxContextMessages ?? undefined
)

// Chat state (streaming + error)
const state = ref({
  isStreaming: false,
  error: null as string | null,
})

const messages = computed(() => messagesStore.getMessagesForSession(props.sessionId))
const canSend = computed(() => !state.value.isStreaming)

// AbortController for cancelling streaming
const abortController = shallowRef<AbortController | null>(null)

const inputText = ref('')
const messagesContainer = ref<HTMLDivElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const documentText = ref<string>('')
const documentTextLoading = ref(false)
const sessionPageCount = ref<number>(0)

// Message editing state
const editingMessageId = ref<string | null>(null)

// Citation expansion state (track which messages have expanded citation footers)
const expandedCitations = ref<Set<string>>(new Set())

// Image lightbox for user message thumbnails
const expandedImageUrl = ref<string | null>(null)

// File icon helpers for user message attachments
function getFileIcon(mimeType?: string, filename?: string): string {
  const mime = (mimeType || '').toLowerCase()
  const ext = filename?.split('.').pop()?.toLowerCase() || ''
  if (mime.includes('pdf') || ext === 'pdf') return 'picture_as_pdf'
  if (['py'].includes(ext)) return 'terminal'
  if (['js', 'jsx', 'ts', 'tsx'].includes(ext)) return 'javascript'
  if (['json'].includes(ext)) return 'data_object'
  if (['sql'].includes(ext)) return 'database'
  if (['md'].includes(ext)) return 'article'
  if (['csv'].includes(ext)) return 'table_chart'
  if (['html', 'htm', 'css', 'scss', 'xml'].includes(ext)) return 'code'
  if (['c', 'cpp', 'h', 'java', 'go', 'rs', 'rb', 'php'].includes(ext)) return 'code'
  if (['sh', 'bash', 'bat', 'cmd'].includes(ext)) return 'terminal'
  if (['yaml', 'yml', 'toml', 'ini', 'conf', 'env'].includes(ext)) return 'settings'
  if (['log'].includes(ext)) return 'receipt_long'
  if (mime.includes('text')) return 'description'
  return 'attach_file'
}

function getFileIconClass(mimeType?: string): string {
  const mime = (mimeType || '').toLowerCase()
  if (mime.includes('pdf')) return 'icon-pdf'
  if (mime.includes('image')) return 'icon-image'
  if (mime.includes('text') || mime.includes('json') || mime.includes('xml') || mime.includes('javascript')) return 'icon-code'
  return 'icon-default'
}

function formatAttSize(bytes: number): string {
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
}

function toggleCitationExpand(msgId: string) {
  if (expandedCitations.value.has(msgId)) {
    expandedCitations.value.delete(msgId)
  } else {
    expandedCitations.value.add(msgId)
  }
  // Trigger reactivity
  expandedCitations.value = new Set(expandedCitations.value)
}

function scrollToCitation(msgId: string, citationIndex: number) {
  // Expand the citations section if not already
  if (!expandedCitations.value.has(msgId)) {
    expandedCitations.value.add(msgId)
    expandedCitations.value = new Set(expandedCitations.value)
  }
  // Scroll to and highlight the citation item after DOM update
  nextTick(() => {
    const msgEl = messagesContainer.value?.querySelector(`[data-message-id="${msgId}"]`)
    if (!msgEl) return
    const citeEl = msgEl.querySelector(`.kb-citation-item[data-cite-idx="${citationIndex}"]`) as HTMLElement
    if (!citeEl) return
    citeEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    citeEl.classList.add('kb-cite-highlight')
    setTimeout(() => citeEl.classList.remove('kb-cite-highlight'), 2000)
  })
}

// Export dialog state
const showExportDialog = ref(false)

// Clear confirmation dialog state
const showClearConfirm = ref(false)

// Tool approval dialog state
const pendingApproval = ref<{
  requestId: string
  toolName: string
  serverName: string
  arguments: Record<string, unknown>
  callId: string
} | null>(null)

// Approval polling during streaming
let approvalPollTimer: ReturnType<typeof setInterval> | null = null

function startApprovalPolling() {
  if (approvalPollTimer) return
  approvalPollTimer = setInterval(async () => {
    // Only poll when streaming and no dialog already shown
    if (!state.value.isStreaming || pendingApproval.value) return
    try {
      const result = await mcpApi.listPendingApprovals()
      if (result.requests && result.requests.length > 0) {
        const req = result.requests[0]
        pendingApproval.value = {
          requestId: req.id,
          toolName: req.tool_name,
          serverName: req.server_name,
          arguments: req.arguments || {},
          callId: '',
        }
      }
    } catch {
      // Ignore poll errors
    }
  }, 2000)
}

function stopApprovalPolling() {
  if (approvalPollTimer) {
    clearInterval(approvalPollTimer)
    approvalPollTimer = null
  }
}

// Thread sidebar resize state
const sidebarWidth = ref(240)
const isSidebarDragging = ref(false)
const sidebarDragStartX = ref(0)
const sidebarDragStartWidth = ref(0)

// Load threads for current session
async function loadThreads() {
  if (!props.sessionId) return

  threadsLoading.value = true
  try {
    const result = await getThreads(props.sessionId)
    threads.value = result.threads

    // Auto-select first thread or create one if none exist
    if (threads.value.length > 0 && !currentThreadId.value) {
      await selectThread(threads.value[0])
    } else if (threads.value.length === 0) {
      await handleCreateThread()
    }
  } catch (e) {
    console.error('Failed to load threads:', e)
  } finally {
    threadsLoading.value = false
  }
}

// Select a thread and load its messages
async function selectThread(thread: ThreadInfo) {
  if (currentThreadId.value === thread.id) return

  currentThreadId.value = thread.id
  messagesStore.clearSessionMessages(props.sessionId) // Clear current messages from store

  try {
    const result = await getThreadMessages(thread.id)
    // Add messages to the store
    for (const msg of result.messages) {
      if (!messagesStore.getMessage(msg.id)) {
        messagesStore.addMessage({
          id: msg.id,
          sessionId: props.sessionId,
          role: msg.role as 'user' | 'assistant',
          content: msg.content,
          blocks: reconstructBlocks((msg as any).blocks),
          status: 'complete',
          createdAt: msg.timestamp,
          selections: (msg as any).selections || undefined,
        })
      }
    }
    scrollToBottom()
  } catch (e) {
    console.error('Failed to load thread messages:', e)
  }
}

// Create a new thread
async function handleCreateThread() {
  if (!props.sessionId) return

  try {
    const result = await createThread(props.sessionId)
    threads.value.unshift(result.thread)
    await selectThread(result.thread)
  } catch (e) {
    console.error('Failed to create thread:', e)
  }
}

// Handle thread created from ThreadList component
function onThreadCreated(thread: ThreadInfo) {
  // Thread is already added by the component, just select it
  selectThread(thread)
}

// Tool states for InputbarTools
const webSearchEnabled = ref(false)
const knowledgeEnabled = ref(false)
const mcpMode = computed({
  get: () => settingsStore.mcpSettings.mode,
  set: (v) => settingsStore.setMcpMode(v),
})
const selectedMcpServers = computed({
  get: () => settingsStore.mcpSettings.selectedServers,
  set: (v) => settingsStore.setSelectedMcpServers(v),
})
const thinkingEffort = ref<ReasoningEffort>('off')
const selectedKnowledgeBases = ref<string[]>([])
// Context range: -2=off (no PDF context), -3=RAG, N>=0=±N pages, -1=full PDF (default)
// Persist per session in localStorage
function getStoredContextRange(sid: string): number {
  try {
    const v = localStorage.getItem(`pdf-context-range-${sid}`)
    if (v !== null) return Number(v)
  } catch {}
  return -1
}
const contextRange = ref<number>(getStoredContextRange(props.sessionId))
watch(contextRange, (v) => {
  try { localStorage.setItem(`pdf-context-range-${props.sessionId}`, String(v)) } catch {}
})
// Also reload when sessionId changes
watch(() => props.sessionId, (sid) => {
  contextRange.value = getStoredContextRange(sid)
})
const contextRangeInput = ref<string>(contextRange.value >= 0 ? String(contextRange.value) : '0')
const showContextMenu = ref(false)
const contextDropdownRef = ref<HTMLElement | null>(null)
const contextRangeInputEl = ref<HTMLInputElement | null>(null)
const contextMenuRef = ref<HTMLElement | null>(null)
const contextMenuStyle = ref<Record<string, string>>({})
const contextBtnRef = ref<HTMLElement | null>(null)

const contextRangeLabel = computed(() => {
  if (contextRange.value === -2) return '关闭'
  if (contextRange.value === -3) return 'RAG'
  if (contextRange.value === -1) return '全文'
  // ±N pages: compute actual page range from selection contexts
  const range = contextRange.value
  const pages = (props.selectionContexts || [])
    .map(s => s.page)
    .filter((p): p is number => p != null)
  const totalPages = sessionPageCount.value || 1
  if (pages.length === 0) {
    // No selection: show full document range
    const startPage = Math.max(1, 1 - range)
    const endPage = Math.min(totalPages, 1 + range)
    return range === 0 ? `±0页` : `第${startPage}-${endPage}页`
  }
  const minPage = Math.min(...pages)
  const maxPage = Math.max(...pages)
  // pages are 0-indexed, display as 1-indexed
  const startPage = Math.max(1, minPage + 1 - range)
  const endPage = Math.min(totalPages, maxPage + 1 + range)
  return `第${startPage}-${endPage}页`
})

const contextRangeIcon = computed(() => {
  if (contextRange.value === -2) return 'block'
  if (contextRange.value === -3) return 'search'
  if (contextRange.value === -1) return 'article'
  return 'swap_horiz'
})

// Close context menu on outside click
function onDocClick(e: MouseEvent) {
  if (!showContextMenu.value) return
  const target = e.target as Node
  if (contextDropdownRef.value?.contains(target)) return
  if (contextMenuRef.value?.contains(target)) return
  showContextMenu.value = false
}

function openContextMenu() {
  if (showContextMenu.value) {
    showContextMenu.value = false
    return
  }
  // Calculate position using fixed positioning
  const btn = contextBtnRef.value
  if (!btn) return
  const rect = btn.getBoundingClientRect()
  const menuW = 200
  const menuH = 220 // approximate
  const vw = window.innerWidth
  const vh = window.innerHeight
  let left = rect.left
  let top: number | undefined
  let bottom: number | undefined
  // Prefer above button
  if (rect.top > menuH + 8) {
    bottom = vh - rect.top + 6
  } else {
    top = rect.bottom + 6
  }
  // Clamp horizontal
  if (left + menuW > vw - 8) left = vw - menuW - 8
  if (left < 8) left = 8
  const style: Record<string, string> = { left: left + 'px' }
  if (bottom !== undefined) style.bottom = bottom + 'px'
  else if (top !== undefined) style.top = top + 'px'
  contextMenuStyle.value = style
  showContextMenu.value = true
}

function incrementContextRange() {
  const n = contextRange.value >= 0 ? contextRange.value : 0
  contextRange.value = n + 1
  contextRangeInput.value = String(contextRange.value)
}

function decrementContextRange() {
  const n = contextRange.value >= 0 ? contextRange.value : 0
  if (n > 0) {
    contextRange.value = n - 1
    contextRangeInput.value = String(contextRange.value)
  }
}
onMounted(async () => {
  document.addEventListener('click', onDocClick)
})
onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
})

function onContextRangeInput() {
  const n = Number(contextRangeInput.value)
  if (contextRangeInput.value !== '' && Number.isFinite(n) && n >= 0) {
    contextRange.value = n
  }
}

// Quote view/edit state
const expandedQuoteIdx = ref<number | null>(null)
const editingQuoteIdx = ref<number | null>(null)
const editingQuoteText = ref('')

// ── Message text selection → Quote popup ─────────────────────────────────────
const quotePopup = ref<{ visible: boolean; x: number; y: number; text: string; role: string }>({
  visible: false, x: 0, y: 0, text: '', role: '',
})

function handleMessagesMouseUp(e: MouseEvent) {
  const sel = window.getSelection()
  if (!sel || sel.isCollapsed || !sel.toString().trim()) {
    // Delay hide to allow click on popup button
    setTimeout(() => { quotePopup.value.visible = false }, 150)
    return
  }
  // Check that selection is inside a message body
  const msgBody = (e.target as HTMLElement)?.closest?.('.message-body')
  if (!msgBody) {
    quotePopup.value.visible = false
    return
  }
  // Determine role from parent .message element
  const msgEl = msgBody.closest('.message')
  const role = msgEl?.classList.contains('user') ? 'user' : 'assistant'
  const text = sel.toString().trim()
  // Position popup near the end of selection
  const range = sel.getRangeAt(0)
  const rect = range.getBoundingClientRect()
  quotePopup.value = {
    visible: true,
    x: rect.left + rect.width / 2,
    y: rect.top - 6,
    text,
    role,
  }
}

function handleQuotePopupClick() {
  if (!quotePopup.value.text) return
  const ctx: SelectionContext = {
    text: quotePopup.value.text,
    type: 'text',
    elementType: 'message_quote',
  }
  emit('addQuote', ctx)
  quotePopup.value.visible = false
  window.getSelection()?.removeAllRanges()
}

// Crop table as image fallback
async function cropTableAsImage(idx: number) {
  const ctx = props.selectionContexts?.[idx]
  if (!ctx || !ctx.bbox) return
  try {
    const base64 = await fetchRegionImageBase64(
      props.sessionId,
      (ctx.page ?? 0) + 1,
      ctx.bbox,
    )
    if (base64) {
      // Update the selection to use image instead of markdown
      ctx.regionImageBase64 = base64
      // Clear text so only the image is shown
      ctx.text = ''
    }
  } catch (e) {
    console.warn('[ChatPanel] Failed to crop table as image:', e)
  }
}

// Check if text looks like a markdown table
function isMarkdownTable(text?: string): boolean {
  if (!text) return false
  const lines = text.trim().split('\n')
  return lines.length >= 2 && lines[0].includes('|') && /\|[\s-]+\|/.test(lines[1])
}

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
  getAttachmentsForSend,
  error: attachmentError,
} = useAttachments()

// Auto-dismiss attachment errors after 3s
watch(attachmentError, (err) => {
  if (err) {
    setTimeout(() => { if (attachmentError.value === err) attachmentError.value = null }, 3000)
  }
})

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
  skillsStore.initialize()
  await loadDocumentText()
  await loadThreads()
  scrollToBottom()
  // Header overflow observer
  if (headerLeftRef.value) {
    _headerRO = new ResizeObserver(() => updateHeaderCompact())
    _headerRO.observe(headerLeftRef.value)
  }
  document.addEventListener('click', onOverflowOutsideClick)
})

onUnmounted(() => {
  if (abortController.value) {
    abortController.value.abort()
    abortController.value = null
  }
  stopApprovalPolling()
  _headerRO?.disconnect()
  document.removeEventListener('click', onOverflowOutsideClick)
})

// Cleanup on unmount
// Watch for session changes
watch(() => props.sessionId, async () => {
  currentThreadId.value = null // Reset thread on session change
  await loadDocumentText()
  await loadThreads()
  scrollToBottom()
})

// Load document text for context
async function loadDocumentText() {
  if (!props.sessionId) return
  try {
    documentTextLoading.value = true
    const [textResult, sessionResult] = await Promise.all([
      getSessionText(props.sessionId),
      getSession(props.sessionId),
    ])
    documentText.value = textResult.text
    sessionPageCount.value = sessionResult.session?.page_count ?? 0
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
  if (!text || !canSend.value || !currentThreadId.value) return

  // Capture image preview data URLs BEFORE clearing (attachments.value has .preview for images)
  const previewMap = new Map<string, string>()
  for (const att of attachments.value) {
    if (att.type === 'image' && att.preview) {
      previewMap.set(att.name, att.preview)
    }
  }

  // Collect attachments before clearing
  const pendingAttachments = hasAttachments.value
    ? await getAttachmentsForSend()
    : undefined

  inputText.value = ''
  clearAtts()

  // Build blocks for attachment display in user message
  // Images → ImageBlock (with data URL from preview or base64), Files → FileBlock
  const attBlocks: import('@/types/message').MessageBlock[] = (pendingAttachments || []).map(att => {
    if (att.type === 'image') {
      // Prefer captured preview data URL, then construct from base64
      const imageUrl = previewMap.get(att.name)
        || (att.base64 ? `data:${att.mimeType || 'image/png'};base64,${att.base64}` : '')
      if (imageUrl) {
        return {
          id: crypto.randomUUID(),
          type: MessageBlockType.IMAGE as const,
          url: imageUrl,
          alt: att.name,
          status: 'complete' as const,
          createdAt: Date.now(),
        } satisfies import('@/types/message').ImageBlock
      }
    }
    return {
      id: crypto.randomUUID(),
      type: MessageBlockType.FILE as const,
      filename: att.name,
      path: att.serverPath || '',
      mimeType: att.mimeType,
      size: att.size || 0,
      status: 'complete' as const,
      createdAt: Date.now(),
    } satisfies import('@/types/message').FileBlock
  })

  // Save selections for history rendering (before clearing)
  const savedSelections = props.selectionContexts && props.selectionContexts.length > 0
    ? props.selectionContexts.map(s => ({
        text: s.text,
        type: s.type,
        page: s.page,
        bbox: s.bbox,
        highlightRects: s.highlightRects,
        captureScale: s.captureScale,
        regionImageBase64: s.regionImageBase64,
        elementType: s.elementType,
      }))
    : undefined

  // Add user message to local store (with selections for rendering)
  const userMsgId = crypto.randomUUID()
  messagesStore.addMessage({
    id: userMsgId,
    sessionId: props.sessionId,
    role: 'user',
    content: text,
    blocks: attBlocks,
    status: 'complete',
    createdAt: new Date().toISOString(),
    selections: savedSelections,
  })

  // Start streaming response
  let assistantMsgId: string = crypto.randomUUID()
  messagesStore.addMessage({
    id: assistantMsgId,
    sessionId: props.sessionId,
    role: 'assistant',
    content: '',
    blocks: [],
    status: 'streaming',
    createdAt: new Date().toISOString(),
  })

  // Create abort controller for cancellation
  abortController.value = new AbortController()

  state.value.isStreaming = true
  state.value.error = null
  startApprovalPolling()

  try {
    // Get provider configuration for tool calling
    const currentProvider = providersStore.currentProvider
    const currentModel = providersStore.currentModel
    const resolvedProviderType = currentModel?.endpointType === 'openai-response'
      ? 'openai-response'
      : currentProvider?.type
    const providerConfig = currentProvider ? {
      providerType: resolvedProviderType,
      apiHost: currentProvider.apiHost,
      apiKey: currentProvider.apiKey,
      modelId: currentModel?.id,
    } : undefined

    // Debug log
    console.log('[PDF Chat] 发送请求:', {
      hasProvider: !!currentProvider,
      providerType: resolvedProviderType,
      endpointType: currentModel?.endpointType,
      apiHost: currentProvider?.apiHost,
      hasApiKey: !!currentProvider?.apiKey,
      modelId: currentModel?.id,
      mcpMode: mcpMode.value,
      selectedMcpServers: selectedMcpServers.value,
      providerConfig,
    })

    // Consume selection contexts if present — merge multiple into one
    let currentSelection: SelectionContext | undefined
    // Collect figure images from selections as additional attachments
    const selectionImageAttachments: Array<{ name: string; type: string; mimeType: string; base64?: string; serverPath?: string; size?: number }> = []

    if (props.selectionContexts && props.selectionContexts.length > 0) {
      // Extract region images from figure selections
      for (let i = 0; i < props.selectionContexts.length; i++) {
        const ctx = props.selectionContexts[i]
        if (ctx.regionImageBase64) {
          // Strip data URL prefix for the base64 payload
          const base64Data = ctx.regionImageBase64.includes(',')
            ? ctx.regionImageBase64
            : `data:image/png;base64,${ctx.regionImageBase64}`
          selectionImageAttachments.push({
            name: `figure_p${(ctx.page ?? 0) + 1}.png`,
            type: 'image',
            mimeType: 'image/png',
            base64: base64Data,
            size: 0,
          })
        }
      }

      if (props.selectionContexts.length === 1) {
        currentSelection = props.selectionContexts[0]
      } else {
        // Merge multiple selections into one combined context
        const combinedText = props.selectionContexts
          .map(s => s.text)
          .join('\n---\n')
        const first = props.selectionContexts[0]
        currentSelection = {
          text: combinedText,
          type: first.type,
          page: first.page,
          bbox: first.bbox,
        }
      }
      emit('clearSelections')
    }

    // Merge selection image attachments with regular attachments
    const allAttachments = [
      ...(pendingAttachments || []),
      ...selectionImageAttachments,
    ]
    const finalAttachments = allAttachments.length > 0 ? allAttachments : undefined

    // Record skill usage
    if (selectedSkill.value) {
      skillsStore.recordUsage(selectedSkill.value.id)
    }

    const generator = streamChat(
      props.sessionId,
      text,
      currentSelection,
      currentThreadId.value,
      abortController.value.signal,
      effectiveMcpMode.value,
      effectiveMcpServers.value,
      providerConfig,
      effectiveSystemPrompt.value || undefined,
      undefined,
      thinkingEffort.value !== 'off' ? thinkingEffort.value : undefined,
      selectedSkillId.value || undefined,
      selectedAssistantId.value || undefined,
      effectiveContextCount.value,
      contextRange.value !== -2,
      finalAttachments,
      savedSelections,
      contextRange.value >= 0 ? contextRange.value : contextRange.value === -1 ? -1 : undefined,
      effectiveKnowledgeBaseIds.value,
    )

    for await (const event of generator) {
      if (event.type === 'chunk' && event.content) {
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg) {
          messagesStore.updateMessage(assistantMsgId, {
            content: (currentMsg.content || '') + event.content,
          })
        }
      } else if (event.type === 'thinking_start') {
        messagesStore.startThinkingBlock(assistantMsgId)
      } else if (event.type === 'thinking_delta' && event.content) {
        messagesStore.appendThinkingText(assistantMsgId, event.content)
      } else if (event.type === 'thinking_complete') {
        messagesStore.finishThinkingBlock(assistantMsgId)
      } else if (event.type === 'tool_call' && event.tool) {
        const blockId = event.call_id || `block_${crypto.randomUUID()}`
        messagesStore.addBlockToMessage(assistantMsgId, {
          id: blockId,
          type: MessageBlockType.TOOL_CALL,
          toolName: event.tool,
          toolId: blockId,
          toolCallId: blockId,
          arguments: event.args || {},
          status: 'running',
        } as ToolCallBlock)
      } else if (event.type === 'tool_result') {
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg && event.call_id) {
          const matchingBlock = currentMsg.blocks.find(
            b => b.type === MessageBlockType.TOOL_CALL && ((b as ToolCallBlock).toolCallId === event.call_id || b.id === event.call_id)
          ) as ToolCallBlock | undefined
          if (matchingBlock) {
            messagesStore.applyBlockOperation({
              type: 'update',
              blockId: matchingBlock.id,
              updates: { result: event.result, status: 'complete' } as Partial<ToolCallBlock>,
            })
          }
        } else if (currentMsg) {
          console.warn('[ChatPanel] tool_result event missing call_id, using fallback matching.')
          const lastRunningToolBlock = [...currentMsg.blocks].reverse().find(
            b => b.type === MessageBlockType.TOOL_CALL && b.status === 'running'
          ) as ToolCallBlock | undefined
          if (lastRunningToolBlock) {
            messagesStore.applyBlockOperation({
              type: 'update',
              blockId: lastRunningToolBlock.id,
              updates: { result: event.result, status: 'complete' } as Partial<ToolCallBlock>,
            })
          }
        }
      } else if (event.type === 'pending_approval') {
        if (event.request_id && event.tool) {
          const toolParts = event.tool.match(/^mcp__(.+?)__(.+)$/)
          const serverName = toolParts ? toolParts[1] : 'unknown'
          const toolName = toolParts ? toolParts[2] : event.tool

          const currentMsg = messagesStore.getMessage(assistantMsgId)
          if (currentMsg && event.call_id) {
            const matchingBlock = currentMsg.blocks.find(
              b => b.type === MessageBlockType.TOOL_CALL && ((b as ToolCallBlock).toolCallId === event.call_id || b.id === event.call_id)
            ) as ToolCallBlock | undefined
            if (matchingBlock) {
              messagesStore.applyBlockOperation({
                type: 'update',
                blockId: matchingBlock.id,
                updates: { approval: 'pending' } as Partial<ToolCallBlock>,
              })
            }
          }

          pendingApproval.value = {
            requestId: event.request_id,
            toolName: toolName,
            serverName: serverName,
            arguments: event.args || {},
            callId: event.call_id || '',
          }
        }
      } else if (event.type === 'kb_citations' && event.kb_citations) {
        // Store KB citations on the assistant message for rendering
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg) {
          messagesStore.updateMessage(assistantMsgId, {
            kbCitations: event.kb_citations,
          } as any)
        }
      } else if (event.type === 'done') {
        const newMessageId = event.message_id
        if (newMessageId && newMessageId !== assistantMsgId) {
          messagesStore.replaceMessageId(assistantMsgId, newMessageId)
          assistantMsgId = newMessageId
        }
        messagesStore.finishStreaming(assistantMsgId)
        const finalMsg = messagesStore.getMessage(assistantMsgId)
        if (finalMsg && finalMsg.blocks.length > 0) {
          const blocksToSave = finalMsg.blocks.map(b => {
            if (b.type === MessageBlockType.THINKING) {
              const tb = b as import('@/types/message').ThinkingBlock
              return {
                id: b.id,
                type: b.type,
                content: tb.content,
                duration: tb.duration,
                collapsed: tb.collapsed,
                status: b.status,
              }
            }
            const block = b as ToolCallBlock
            return {
              id: b.id,
              type: b.type,
              toolName: block.toolName,
              toolId: block.toolId,
              toolCallId: block.toolCallId,
              arguments: block.arguments ?? (b as any).args,
              result: block.result,
              status: b.status,
            }
          })
          updateMessageBlocks(assistantMsgId, blocksToSave).catch(e => {
            console.error('Failed to save message blocks:', e)
          })
        }
      } else if (event.type === 'error') {
        messagesStore.setMessageStatus(assistantMsgId, 'error')
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg) {
          messagesStore.updateMessage(assistantMsgId, {
            content: currentMsg.content + `\n\nError: ${event.content || 'Unknown error'}`,
          })
        }
      }
    }

    // Update thread message count locally
    const thread = threads.value.find(t => t.id === currentThreadId.value)
    if (thread) {
      thread.message_count += 2
    }

  } catch (e) {
    if ((e as Error).name !== 'AbortError') {
      console.error('Streaming error:', e)
      messagesStore.setMessageStatus(assistantMsgId, 'error')
    }
  } finally {
    // Always finalize message if still streaming (handles abort, normal end, error)
    const finalMsg = messagesStore.getMessage(assistantMsgId)
    if (finalMsg && finalMsg.status === 'streaming') {
      messagesStore.finishStreaming(assistantMsgId)
    }
    state.value.isStreaming = false
    abortController.value = null
    stopApprovalPolling()
    scrollToBottom()
  }
}

/** Stop the current generation */
function stopGeneration() {
  if (abortController.value) {
    abortController.value.abort()
    abortController.value = null
  }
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

// Sidebar resize drag handlers
function startSidebarDrag(e: MouseEvent) {
  isSidebarDragging.value = true
  sidebarDragStartX.value = e.clientX
  sidebarDragStartWidth.value = sidebarWidth.value
  document.addEventListener('mousemove', onSidebarDrag)
  document.addEventListener('mouseup', stopSidebarDrag)
}

function onSidebarDrag(e: MouseEvent) {
  if (!isSidebarDragging.value) return
  const delta = e.clientX - sidebarDragStartX.value
  sidebarWidth.value = Math.min(Math.max(sidebarDragStartWidth.value + delta, 180), 400)
}

function stopSidebarDrag() {
  isSidebarDragging.value = false
  document.removeEventListener('mousemove', onSidebarDrag)
  document.removeEventListener('mouseup', stopSidebarDrag)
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

// Drag-and-drop attachments (Cherry Studio style)
const isDragOver = ref(false)

function handleDragOver(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragOver.value = true
}

function handleDragLeave(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragOver.value = false
}

async function handleDrop(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragOver.value = false
  const files = e.dataTransfer?.files
  if (files && files.length > 0) {
    await addFiles(files)
  }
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

// Clear all messages in current thread (via API and local)
async function handleClearMessages() {
  if (!currentThreadId.value) return

  try {
    await clearThreadMessages(currentThreadId.value)
    messagesStore.clearSessionMessages(props.sessionId)

    // Update thread message count locally
    const thread = threads.value.find(t => t.id === currentThreadId.value)
    if (thread) {
      thread.message_count = 0
    }
  } catch (e) {
    console.error('Failed to clear messages:', e)
  }
}

async function confirmClearMessages() {
  showClearConfirm.value = false
  await handleClearMessages()
}

// Tool approval handlers
function handleApprovalApproved() {
  console.log('[ChatPanel] Tool approval approved')
  pendingApproval.value = null
}

function handleApprovalRejected(reason?: string) {
  console.log('[ChatPanel] Tool approval rejected:', reason)
  pendingApproval.value = null
}

function handleApprovalExpired() {
  console.log('[ChatPanel] Tool approval expired')
  pendingApproval.value = null
}

// Retry from user message - finds the next assistant message and regenerates it
async function handleRetryFromUserMessage(userMsgId: string) {
  if (state.value.isStreaming || !currentThreadId.value) return

  // Find the user message
  const userMsgIndex = messages.value.findIndex((m) => m.id === userMsgId)
  if (userMsgIndex === -1) return

  // Find the next assistant message after this user message
  let assistantMsgId: string | null = null
  for (let i = userMsgIndex + 1; i < messages.value.length; i++) {
    if (messages.value[i].role === 'assistant') {
      assistantMsgId = messages.value[i].id
      break
    }
  }

  if (assistantMsgId) {
    // If there's a following assistant message, regenerate it
    await handleRegenerate(assistantMsgId)
  } else {
    // No assistant message follows - this shouldn't normally happen,
    // but we could resend the user's query as a new message
    const userMsg = messages.value[userMsgIndex]
    if (userMsg && userMsg.content) {
      // Set input and send
      inputText.value = userMsg.content
      await handleSend()
    }
  }
}

// Regenerate response from a specific assistant message (only replaces that message)
async function handleRegenerate(originalAssistantMsgId: string) {
  if (state.value.isStreaming || !currentThreadId.value) return

  // Use let so we can update the ID after backend creates new message
  let assistantMsgId = originalAssistantMsgId

  // Find the assistant message
  const assistantMsg = messages.value.find((m) => m.id === assistantMsgId)
  if (!assistantMsg || assistantMsg.role !== 'assistant') return

  // Find the user message before this assistant message
  const assistantMsgIndex = messages.value.findIndex((m) => m.id === assistantMsgId)
  let userMsg = null
  for (let i = assistantMsgIndex - 1; i >= 0; i--) {
    if (messages.value[i].role === 'user') {
      userMsg = messages.value[i]
      break
    }
  }

  if (!userMsg) return

  // Delete only the assistant message from backend
  try {
    await deleteMessage(assistantMsgId)
  } catch (e) {
    console.error('Failed to delete assistant message:', e)
    return
  }

  // Clear and reuse the existing assistant message in local store
  // This keeps it in the same position
  messagesStore.updateMessage(assistantMsgId, {
    content: '',
    blocks: [],
    status: 'streaming',
  })

  // Stream new response into the existing message slot
  state.value.isStreaming = true
  abortController.value = new AbortController()
  startApprovalPolling()

  try {
    // Get provider configuration for tool calling
    const currentProvider = providersStore.currentProvider
    const currentModel = providersStore.currentModel
    const resolvedProviderType = currentModel?.endpointType === 'openai-response'
      ? 'openai-response'
      : currentProvider?.type
    const providerConfig = currentProvider ? {
      providerType: resolvedProviderType,
      apiHost: currentProvider.apiHost,
      apiKey: currentProvider.apiKey,
      modelId: currentModel?.id,
    } : undefined
    const generator = streamChat(
      props.sessionId,
      userMsg.content,
      undefined, // selection
      currentThreadId.value,
      abortController.value.signal,
      effectiveMcpMode.value,
      effectiveMcpServers.value,
      providerConfig,
      effectiveSystemPrompt.value || undefined,
      true, // regenerate: skip creating duplicate user message
      thinkingEffort.value !== 'off' ? thinkingEffort.value : undefined,
      selectedSkillId.value || undefined,
      selectedAssistantId.value || undefined,
      effectiveContextCount.value,
      contextRange.value !== -2,
      undefined, // attachments
      undefined, // selections
      contextRange.value >= 0 ? contextRange.value : contextRange.value === -1 ? -1 : undefined,
      effectiveKnowledgeBaseIds.value,
    )

    for await (const event of generator) {
      if (event.type === 'chunk' && event.content) {
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg) {
          messagesStore.updateMessage(assistantMsgId, {
            content: (currentMsg.content || '') + event.content,
          })
        }
      } else if (event.type === 'thinking_start') {
        messagesStore.startThinkingBlock(assistantMsgId)
      } else if (event.type === 'thinking_delta' && event.content) {
        messagesStore.appendThinkingText(assistantMsgId, event.content)
      } else if (event.type === 'thinking_complete') {
        messagesStore.finishThinkingBlock(assistantMsgId)
      } else if (event.type === 'tool_call' && event.tool) {
        // Add tool call block with call_id for precise matching
        const blockId = event.call_id || `block_${crypto.randomUUID()}`
        messagesStore.addBlockToMessage(assistantMsgId, {
          id: blockId,
          type: MessageBlockType.TOOL_CALL,
          toolName: event.tool,
          toolId: blockId,
          toolCallId: blockId,  // Use blockId (which is event.call_id or fallback)
          arguments: event.args || {},
          status: 'running',
        } as ToolCallBlock)
      } else if (event.type === 'tool_result') {
        // Update tool call block with result using call_id for precise matching
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg && event.call_id) {
          // Find block by call_id for precise matching
          const matchingBlock = currentMsg.blocks.find(
            b => b.type === MessageBlockType.TOOL_CALL && ((b as ToolCallBlock).toolCallId === event.call_id || b.id === event.call_id)
          ) as ToolCallBlock | undefined
          if (matchingBlock) {
            messagesStore.applyBlockOperation({
              type: 'update',
              blockId: matchingBlock.id,
              updates: { result: event.result, status: 'complete' } as Partial<ToolCallBlock>,
            })
          }
        } else if (currentMsg) {
          // Fallback: find the last running tool call block (legacy behavior)
          console.warn('[ChatPanel] tool_result event missing call_id, using fallback matching. This may cause issues with concurrent tool calls.')
          const lastRunningToolBlock = [...currentMsg.blocks].reverse().find(
            b => b.type === MessageBlockType.TOOL_CALL && b.status === 'running'
          ) as ToolCallBlock | undefined
          if (lastRunningToolBlock) {
            messagesStore.applyBlockOperation({
              type: 'update',
              blockId: lastRunningToolBlock.id,
              updates: { result: event.result, status: 'complete' } as Partial<ToolCallBlock>,
            })
          }
        }
      } else if (event.type === 'kb_citations' && event.kb_citations) {
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg) {
          messagesStore.updateMessage(assistantMsgId, {
            kbCitations: event.kb_citations,
          } as any)
        }
      } else if (event.type === 'done') {
        // Backend created a new message, sync the ID
        const newMessageId = event.message_id
        if (newMessageId && newMessageId !== assistantMsgId) {
          messagesStore.replaceMessageId(assistantMsgId, newMessageId)
          // Update local reference for block saving
          assistantMsgId = newMessageId
        }
        messagesStore.finishStreaming(assistantMsgId)
        // Save blocks to backend
        const finalMsg = messagesStore.getMessage(assistantMsgId)
        if (finalMsg && finalMsg.blocks.length > 0) {
          const blocksToSave = finalMsg.blocks.map(b => {
            if (b.type === MessageBlockType.THINKING) {
              const tb = b as import('@/types/message').ThinkingBlock
              return {
                id: b.id,
                type: b.type,
                content: tb.content,
                duration: tb.duration,
                collapsed: tb.collapsed,
                status: b.status,
              }
            }
            const block = b as ToolCallBlock
            return {
              id: b.id,
              type: b.type,
              toolName: block.toolName,
              toolId: block.toolId,
              toolCallId: block.toolCallId,
              arguments: block.arguments ?? (b as any).args,
              result: block.result,
              status: b.status,
            }
          })
          updateMessageBlocks(assistantMsgId, blocksToSave).catch(e => {
            console.error('Failed to save message blocks:', e)
          })
        }
      } else if (event.type === 'error') {
        messagesStore.setMessageStatus(assistantMsgId, 'error')
        const currentMsg = messagesStore.getMessage(assistantMsgId)
        if (currentMsg) {
          messagesStore.updateMessage(assistantMsgId, {
            content: currentMsg.content + `\n\nError: ${event.content || 'Unknown error'}`,
          })
        }
      }
    }
  } catch (e) {
    if ((e as Error).name !== 'AbortError') {
      console.error('Regenerate streaming error:', e)
      messagesStore.setMessageStatus(assistantMsgId, 'error')
    }
  } finally {
    const finalMsg = messagesStore.getMessage(assistantMsgId)
    if (finalMsg && finalMsg.status === 'streaming') {
      messagesStore.finishStreaming(assistantMsgId)
    }
    state.value.isStreaming = false
    abortController.value = null
    stopApprovalPolling()
  }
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

  // Delete this message and all subsequent messages
  const index = messages.value.findIndex((m) => m.id === messageId)
  if (index !== -1) {
    const messagesToDelete = messages.value.slice(index)
    for (const msg of messagesToDelete) {
      messagesStore.deleteMessage(msg.id)
    }
  }

  // Resend using backend stream path
  inputText.value = newContent
  await nextTick()
  await handleSend()
}

// Delete a single message
async function handleDeleteMessage(messageId: string) {
  try {
    // Call backend API to delete from database
    await deleteMessage(messageId)

    // Update local store
    messagesStore.deleteMessage(messageId)

    // Update thread message count locally
    const thread = threads.value.find(t => t.id === currentThreadId.value)
    if (thread) {
      thread.message_count = Math.max(0, thread.message_count - 1)
    }
  } catch (e) {
    console.error('Failed to delete message:', e)
  }
}
</script>

<template>
  <div
    class="chat-panel"
    :class="{ 'sidebar-open': showThreadSidebar, 'drag-over': isDragOver }"
    @dragover="handleDragOver"
    @dragleave="handleDragLeave"
    @drop="handleDrop"
  >
    <!-- Thread Sidebar -->
    <Transition name="slide-left">
      <div v-if="showThreadSidebar" class="thread-sidebar" :style="{ width: sidebarWidth + 'px' }">
        <ThreadList
          :session-id="sessionId"
          :current-thread-id="currentThreadId"
          @select="selectThread"
          @thread-created="onThreadCreated"
        />
        <!-- Resize handle -->
        <div class="sidebar-resize-handle" @mousedown="startSidebarDrag">
          <div class="resize-line"></div>
        </div>
      </div>
    </Transition>

    <!-- Main Chat Area -->
    <div class="chat-main">
      <!-- Header -->
      <div class="chat-header">
        <div ref="headerLeftRef" class="header-left">
          <button
            class="header-btn"
            :class="{ active: showThreadSidebar }"
            title="对话历史"
            @click="showThreadSidebar = !showThreadSidebar"
          >
            <span class="material-symbols-outlined">forum</span>
            <span v-if="threads.length > 1" class="thread-count">{{ threads.length }}</span>
          </button>
          <ModelSelector :compact="true" :show-provider-name="false" />
          <template v-if="!headerCompact">
            <SkillSelector v-model="selectedSkillId" />
            <AssistantSelector v-model="selectedAssistantId" />
            <button
              v-if="hasSkillVariables"
              class="header-btn var-toggle"
              :class="{ active: showVariablePanel }"
              title="变量设置"
              @click="showVariablePanel = !showVariablePanel"
            >
              <span class="material-symbols-outlined">data_object</span>
            </button>
          </template>
          <div v-else ref="overflowBtnRef" class="overflow-trigger">
            <button class="header-btn" title="更多选项" @click.stop="openOverflowMenu">
              <span class="material-symbols-outlined">more_horiz</span>
            </button>
          </div>
        </div>
        <div class="header-right">
          <button
            class="header-btn"
            :class="{ active: props.showHistoryHighlights }"
            title="高亮所有引用"
            @click="emit('toggleHistoryHighlights')"
          >
            <span class="material-symbols-outlined">highlight</span>
          </button>
          <button class="header-btn" title="导出对话" @click="showExportDialog = true">
            <span class="material-symbols-outlined">download</span>
          </button>
          <button class="header-btn" title="清空对话" @click="showClearConfirm = true">
            <span class="material-symbols-outlined">delete_sweep</span>
          </button>
        </div>
      </div>

      <!-- Overflow menu (teleported to body) -->
      <Teleport to="body">
        <Transition name="fade-slide">
          <div v-if="showOverflowMenu && headerCompact" class="header-overflow-dropdown" :style="overflowMenuStyle">
            <div class="overflow-item">
              <span class="overflow-label">
                <span class="material-symbols-outlined">psychology</span>
                技能
              </span>
              <SkillSelector v-model="selectedSkillId" />
            </div>
            <div class="overflow-item">
              <span class="overflow-label">
                <span class="material-symbols-outlined">assistant</span>
                助手
              </span>
              <AssistantSelector v-model="selectedAssistantId" />
            </div>
            <div v-if="hasSkillVariables" class="overflow-item">
              <button
                class="header-btn var-toggle"
                :class="{ active: showVariablePanel }"
                title="变量设置"
                @click="showVariablePanel = !showVariablePanel; showOverflowMenu = false"
              >
                <span class="material-symbols-outlined">data_object</span>
                <span class="overflow-btn-label">变量设置</span>
              </button>
            </div>
          </div>
        </Transition>
      </Teleport>

    <!-- Messages -->
    <div ref="messagesContainer" class="messages-container" @mouseup="handleMessagesMouseUp">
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
            <span v-if="msg.role === 'assistant' && (msg as any).kbCitations?.length" class="kb-badge">📚 基于知识库</span>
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

          <!-- Quoted selections from PDF -->
          <div v-if="msg.selections && msg.selections.length > 0 && msg.role === 'user'" class="message-selections">
            <div v-for="(sel, sIdx) in msg.selections" :key="sIdx" class="message-selection-item" @click="emit('locateSelection', sel)">
              <span class="selection-page-badge">p.{{ (sel.page ?? 0) + 1 }}</span>
              <img v-if="sel.regionImageBase64" :src="sel.regionImageBase64" class="selection-thumbnail" />
              <MarkdownRenderer v-else-if="isMarkdownTable(sel.text)" :content="sel.text || ''" class="selection-markdown-preview" />
              <span v-else class="selection-preview">{{ sel.text?.slice(0, 80) }}{{ (sel.text?.length ?? 0) > 80 ? '...' : '' }}</span>
            </div>
          </div>

          <!-- Message content: use BlockRenderer for blocks, fallback to MarkdownRenderer -->
          <div v-if="editingMessageId !== msg.id || msg.role !== 'user'" class="message-content" :class="{ 'markdown-body': msg.role === 'assistant' }">
            <template v-if="msg.role === 'assistant' && hasBlocks(msg)">
              <!-- Render tool call blocks -->
              <BlockRenderer
                v-for="block in msg.blocks"
                :key="block.id"
                :block="block"
                :is-streaming="msg.status === 'streaming'"
              />
              <!-- Also render text content if present -->
              <MarkdownRenderer
                v-if="msg.content"
                :content="msg.content"
                :is-streaming="msg.status === 'streaming'"
                @citationClick="(idx: number) => scrollToCitation(msg.id, idx)"
              />
            </template>
            <template v-else-if="msg.role === 'assistant'">
              <MarkdownRenderer
                :content="msg.content"
                :is-streaming="msg.status === 'streaming'"
                @citationClick="(idx: number) => scrollToCitation(msg.id, idx)"
              />
            </template>
            <template v-else>
              <!-- User image attachments: thumbnails grid -->
              <div v-if="msg.blocks?.some(b => b.type === 'image')" class="user-images">
                <div
                  v-for="block in msg.blocks.filter(b => b.type === 'image')"
                  :key="block.id"
                  class="user-image-thumb"
                  @click="expandedImageUrl = (block as any).url"
                >
                  <img :src="(block as any).url" :alt="(block as any).alt || ''" />
                </div>
              </div>
              <!-- User text -->
              <span v-if="msg.content">{{ msg.content }}</span>
              <!-- User file attachments: compact cards -->
              <div v-if="msg.blocks?.some(b => b.type === 'file')" class="user-files">
                <div
                  v-for="block in msg.blocks.filter(b => b.type === 'file')"
                  :key="block.id"
                  class="user-file-card"
                >
                  <div class="ufc-icon" :class="getFileIconClass((block as any).mimeType)">
                    <span class="material-symbols-outlined">{{ getFileIcon((block as any).mimeType, (block as any).filename) }}</span>
                  </div>
                  <div class="ufc-info">
                    <span class="ufc-name" :title="(block as any).filename">{{ (block as any).filename }}</span>
                    <span v-if="(block as any).size" class="ufc-size">{{ formatAttSize((block as any).size) }}</span>
                  </div>
                </div>
              </div>
            </template>
          </div>

          <!-- Knowledge Base Citations -->
          <div v-if="msg.role === 'assistant' && (msg as any).kbCitations?.length" class="kb-citations" :data-msg-id="msg.id">
            <div class="kb-citations-header" @click="toggleCitationExpand(msg.id)">
              <span class="material-symbols-outlined">menu_book</span>
              <span>参考来源</span>
              <span class="kb-cite-count">{{ (msg as any).kbCitations.length }} 条</span>
              <span class="material-symbols-outlined kb-cite-chevron" :class="{ expanded: expandedCitations.has(msg.id) }">expand_more</span>
            </div>
            <Transition name="kc-slide">
              <div v-if="expandedCitations.has(msg.id)" class="kb-citations-body">
                <div v-for="(cite, cIdx) in (msg as any).kbCitations" :key="cIdx" class="kb-citation-item" :data-cite-idx="cIdx + 1">
                  <div class="kb-cite-source">
                    <span class="kb-cite-number">[{{ cIdx + 1 }}]</span>
                    <span class="material-symbols-outlined">description</span>
                    <span>{{ cite.source }}</span>
                    <span v-if="cite.page != null" class="kb-cite-page">第{{ cite.page }}页</span>
                    <span class="kb-cite-score">{{ (cite.score * 100).toFixed(0) }}%</span>
                  </div>
                  <div class="kb-cite-snippet">{{ cite.snippet }}</div>
                </div>
              </div>
            </Transition>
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
            @retry="handleRetryFromUserMessage"
          />
        </div>
      </div>
      </template>
    </div>

    <!-- Quote selection popup (Teleport to body for proper z-index) -->
    <Teleport to="body">
      <Transition name="quote-popup">
        <div
          v-if="quotePopup.visible"
          class="quote-selection-popup"
          :style="{ left: `${quotePopup.x}px`, top: `${quotePopup.y}px` }"
          @mousedown.prevent
        >
          <button class="quote-popup-btn" @click="handleQuotePopupClick">
            <span class="material-symbols-outlined">format_quote</span>
            引用
          </button>
        </div>
      </Transition>
    </Teleport>

    <!-- Error display -->
    <div v-if="state.error" class="error-bar">
      <span class="material-symbols-outlined">error</span>
      {{ state.error }}
    </div>

    <!-- Tool Approval - 内联在输入框上方 -->
    <Transition name="approval-expand">
      <div v-if="pendingApproval" class="approval-inline">
        <ToolApprovalDialog
          :request-id="pendingApproval.requestId"
          :tool-name="pendingApproval.toolName"
          :server-name="pendingApproval.serverName"
          :arguments="pendingApproval.arguments"
          :timeout="60"
          @approved="handleApprovalApproved"
          @rejected="handleApprovalRejected"
          @expired="handleApprovalExpired"
        />
      </div>
    </Transition>

    <!-- Input area -->
    <div class="input-area">
      <!-- Drag handle (input height resizer) -->
      <div class="input-resizer" @mousedown="startDrag">
        <div class="resizer-line"></div>
      </div>

      <!-- Tool buttons -->
      <InputbarTools
        v-model:web-search-enabled="webSearchEnabled"
        v-model:knowledge-enabled="knowledgeEnabled"
        v-model:thinking-effort="thinkingEffort"
        v-model:selected-knowledge-bases="selectedKnowledgeBases"
        v-model:mcp-mode="mcpMode"
        v-model:selected-mcp-servers="selectedMcpServers"
        :disabled="state.isStreaming"
      />

      <!-- Context range dropdown (integrated into input row below) -->

      <!-- Skill variable input panel -->
      <VariableInputDialog
        v-if="hasSkillVariables"
        v-model="skillVariableValues"
        :variables="selectedSkill!.promptVariables"
        :visible="showVariablePanel"
        @close="showVariablePanel = false"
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

      <!-- Hidden file input for attachments (broad accept like Cherry Studio) -->
      <input
        ref="fileInputRef"
        type="file"
        multiple
        accept="image/*,.pdf,.txt,.md,.csv,.json,.py,.js,.jsx,.ts,.tsx,.yaml,.yml,.log,.xml,.html,.htm,.css,.scss,.sh,.c,.cpp,.h,.java,.go,.rs,.rb,.php,.sql,.lua,.toml,.ini,.env"
        style="display: none;"
        @change="handleFileAttach"
      />

      <!-- Attachment bar -->
      <AttachmentBar
        :attachments="attachments"
        @remove="removeAttachment"
      />

      <!-- Attachment error toast (auto-dismiss) -->
      <Transition name="att-error">
        <div v-if="attachmentError" class="attachment-error" @click="attachmentError = null">
          <span class="material-symbols-outlined">warning</span>
          {{ attachmentError }}
        </div>
      </Transition>

      <!-- Selection context indicator (multiple quotes) -->
      <div v-if="selectionContexts && selectionContexts.length > 0" class="selection-indicator-group">
        <div class="selection-header">
          <span class="material-symbols-outlined">format_quote</span>
          <span class="selection-count">{{ selectionContexts.length }} 条引用</span>
          <button class="selection-clear" title="清除所有引用" @click="emit('clearSelections')">
            <span class="material-symbols-outlined">delete_sweep</span>
          </button>
        </div>
        <div class="selection-items">
          <div v-for="(ctx, idx) in selectionContexts" :key="idx" class="selection-item" :class="{ expanded: expandedQuoteIdx === idx, 'is-message-quote': ctx.elementType === 'message_quote' }">
            <!-- Collapsed view -->
            <div class="selection-item-header" @click="expandedQuoteIdx = expandedQuoteIdx === idx ? null : idx; editingQuoteIdx = null">
              <span v-if="ctx.elementType === 'message_quote'" class="selection-page msg-quote-badge" title="消息引用">
                <span class="material-symbols-outlined">chat</span>
              </span>
              <span v-else-if="ctx.regionImageBase64" class="material-symbols-outlined selection-img-icon" title="已附带图片">image</span>
              <span class="selection-text">{{ ctx.text.slice(0, 60) }}{{ ctx.text.length > 60 ? '...' : '' }}</span>
              <span class="selection-page" v-if="ctx.elementType !== 'message_quote' && ctx.page != null">p.{{ ctx.page + 1 }}</span>
              <button v-if="ctx.elementType !== 'message_quote'" class="selection-locate" title="定位到原文" @click.stop="emit('locateSelection', ctx)">
                <span class="material-symbols-outlined">my_location</span>
              </button>
              <span class="material-symbols-outlined expand-icon">{{ expandedQuoteIdx === idx ? 'expand_less' : 'expand_more' }}</span>
              <button class="selection-remove" title="移除此引用" @click.stop="emit('removeSelection', idx); if (expandedQuoteIdx === idx) expandedQuoteIdx = null">
                <span class="material-symbols-outlined">close</span>
              </button>
            </div>
            <!-- Expanded view -->
            <div v-if="expandedQuoteIdx === idx" class="selection-expanded">
              <!-- Figure image preview -->
              <img v-if="ctx.regionImageBase64" :src="ctx.regionImageBase64" class="quote-region-image" alt="Figure preview" />
              <template v-if="editingQuoteIdx === idx">
                <textarea
                  class="quote-edit-textarea"
                  v-model="editingQuoteText"
                  rows="3"
                  @keydown.ctrl.enter="emit('updateSelection', idx, editingQuoteText); editingQuoteIdx = null"
                  @keydown.escape="editingQuoteIdx = null"
                ></textarea>
                <div class="quote-edit-actions">
                  <button class="quote-edit-btn save" @click="emit('updateSelection', idx, editingQuoteText); editingQuoteIdx = null">
                    <span class="material-symbols-outlined">check</span> 保存
                  </button>
                  <button class="quote-edit-btn cancel" @click="editingQuoteIdx = null">
                    <span class="material-symbols-outlined">close</span> 取消
                  </button>
                </div>
              </template>
              <template v-else>
                <MarkdownRenderer v-if="ctx.elementType === 'table' && !ctx.regionImageBase64" :content="ctx.text" class="quote-full-text quote-markdown-table" />
                <div v-else class="quote-full-text">{{ ctx.text }}</div>
                <div class="quote-action-row">
                  <button v-if="ctx.elementType === 'table' && !ctx.regionImageBase64" class="quote-edit-trigger" @click.stop="cropTableAsImage(idx)" title="表格识别有误？裁剪为图片">
                    <span class="material-symbols-outlined">crop</span> 裁剪为图片
                  </button>
                  <button class="quote-edit-trigger" @click.stop="editingQuoteIdx = idx; editingQuoteText = ctx.text">
                    <span class="material-symbols-outlined">edit</span> 编辑
                  </button>
                </div>
              </template>
            </div>
          </div>
        </div>
      </div>

      <div class="input-row">
        <button
          class="attach-btn"
          title="Attach file"
          :disabled="state.isStreaming"
          @click="triggerFileAttach"
        >
          <span class="material-symbols-outlined">attach_file</span>
        </button>
        <!-- Context range dropdown button -->
        <div class="context-dropdown-wrap" ref="contextDropdownRef">
          <button
            ref="contextBtnRef"
            class="attach-btn"
            :class="{ active: contextRange !== -2 }"
            :title="'上下文: ' + contextRangeLabel"
            :disabled="state.isStreaming"
            @click="openContextMenu"
          >
            <span class="material-symbols-outlined">{{ contextRangeIcon }}</span>
          </button>
          <Teleport to="body">
          <Transition name="ctx-menu">
            <div v-if="showContextMenu" class="context-menu" :style="contextMenuStyle" ref="contextMenuRef">
              <div
                class="context-menu-item"
                :class="{ active: contextRange === -2 }"
                @click="contextRange = -2; contextRangeInput = ''; showContextMenu = false"
              >
                <span class="material-symbols-outlined">block</span>
                <span>关闭</span>
              </div>
              <div
                class="context-menu-item"
                :class="{ active: contextRange === -3 }"
                @click="contextRange = -3; contextRangeInput = ''; showContextMenu = false"
              >
                <span class="material-symbols-outlined">search</span>
                <span>RAG</span>
              </div>
              <div
                class="context-menu-item has-input"
                :class="{ active: contextRange >= 0 }"
                @click.stop="contextRangeInputEl?.focus()"
              >
                <span class="material-symbols-outlined">swap_horiz</span>
                <span>±</span>
                <input
                  ref="contextRangeInputEl"
                  type="number"
                  min="0"
                  class="ctx-page-input"
                  v-model="contextRangeInput"
                  placeholder="N"
                  @input="onContextRangeInput"
                  @keydown.enter="contextRange >= 0 ? showContextMenu = false : null"
                />
                <div class="ctx-arrow-btns">
                  <button class="ctx-arrow-btn" @click.stop="incrementContextRange" title="+1">▲</button>
                  <button class="ctx-arrow-btn" @click.stop="decrementContextRange" title="-1">▼</button>
                </div>
                <span>页</span>
                <span v-if="contextRange >= 0" class="ctx-range-hint">（{{ contextRangeLabel }}）</span>
              </div>
              <div
                class="context-menu-item"
                :class="{ active: contextRange === -1 }"
                @click="contextRange = -1; contextRangeInput = ''; showContextMenu = false"
              >
                <span class="material-symbols-outlined">article</span>
                <span>全文</span>
              </div>
            </div>
          </Transition>
          </Teleport>
        </div>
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
            @click="stopGeneration"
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
    <!-- End of chat-main -->

    <!-- Export Dialog -->
    <ExportDialog
      v-model:visible="showExportDialog"
      :messages="messages"
      :session-title="'PDF Chat Export'"
    />

    <!-- Clear Confirmation Dialog -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="showClearConfirm" class="dialog-overlay" @click.self="showClearConfirm = false">
          <div class="clear-dialog">
            <div class="dialog-icon">
              <span class="material-symbols-outlined">delete_sweep</span>
            </div>
            <h3 class="dialog-title">清空对话</h3>
            <p class="dialog-message">
              确定要清空所有对话记录吗？此操作无法撤销。
            </p>
            <div class="dialog-actions">
              <button class="btn-cancel" @click="showClearConfirm = false">取消</button>
              <button class="btn-confirm" @click="confirmClearMessages">清空</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>

    <!-- Drag overlay -->
    <div v-if="isDragOver" class="chat-drag-overlay">
      <span class="material-symbols-outlined">attach_file</span>
      <p>拖放文件到此处添加附件</p>
    </div>

    <!-- Image lightbox for user attachment previews -->
    <Teleport to="body">
      <div v-if="expandedImageUrl" class="user-image-lightbox" @click="expandedImageUrl = null">
        <img :src="expandedImageUrl" alt="" />
      </div>
    </Teleport>

  </div>
</template>

<style scoped>
.chat-panel {
  display: flex;
  flex-direction: row;
  height: 100%;
  overflow: hidden;
  background: var(--bg-main);
}

/* Thread Sidebar */
.thread-sidebar {
  position: relative;
  flex-shrink: 0;
  background: var(--bg-panel);
  overflow: hidden;
}

/* Sidebar resize handle - matches SplitPane style */
.sidebar-resize-handle {
  position: absolute;
  top: 0;
  right: 0;
  width: 4px;
  height: 100%;
  cursor: ew-resize;
  z-index: 10;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: center;
}

.sidebar-resize-handle .resize-line {
  width: 1px;
  height: 100%;
  background: var(--c-border, rgba(255, 255, 255, 0.1));
  transition: background-color 0.15s ease;
}

.sidebar-resize-handle:hover .resize-line,
.sidebar-resize-handle:active .resize-line {
  background: var(--c-primary, #00f2ff);
}

/* Sidebar slide transition */
.slide-left-enter-active,
.slide-left-leave-active {
  transition: all 0.2s ease;
}

.slide-left-enter-from,
.slide-left-leave-to {
  width: 0;
  opacity: 0;
}

/* Main Chat Area */
.chat-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
}

/* Header */
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  padding: 6px 8px;
  border-bottom: var(--border-base);
  background: var(--bg-panel);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 0;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.overflow-trigger {
  flex-shrink: 0;
}

/* Thread count badge */
.thread-count {
  font-size: 0.65rem;
  font-weight: 600;
  padding: 1px 4px;
  background: var(--c-primary);
  color: var(--bg-main);
  border-radius: 8px;
  min-width: 14px;
  text-align: center;
}

.header-btn {
  width: 28px;
  height: 28px;
  min-width: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
  flex-shrink: 0;
}

.header-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.header-btn.active {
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

/* Attachment error toast */
.attachment-error {
  padding: 6px 14px;
  background: rgba(255, 165, 0, 0.12);
  color: #f59e0b;
  font-size: 0.8rem;
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.attachment-error .material-symbols-outlined {
  font-size: 16px;
}

.att-error-enter-active,
.att-error-leave-active {
  transition: all 0.2s ease;
}
.att-error-enter-from,
.att-error-leave-to {
  opacity: 0;
  max-height: 0;
  padding-top: 0;
  padding-bottom: 0;
}

/* Drag overlay */
.chat-drag-overlay {
  position: absolute;
  inset: 0;
  background: rgba(0, 242, 255, 0.06);
  border: 2px dashed var(--c-primary, #00f2ff);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  z-index: 100;
  pointer-events: none;
}

.chat-drag-overlay .material-symbols-outlined {
  font-size: 40px;
  color: var(--c-primary, #00f2ff);
  opacity: 0.7;
}

.chat-drag-overlay p {
  margin-top: 8px;
  font-size: 0.85rem;
  color: var(--c-primary, #00f2ff);
}

.chat-panel.drag-over {
  outline: 2px dashed var(--c-primary, #00f2ff);
  outline-offset: -2px;
}

/* Input area */
.input-area {
  display: flex;
  flex-direction: column;
  background: var(--bg-panel);
}

/* Selection context indicator - multiple quotes */
.selection-indicator-group {
  border-bottom: 1px solid var(--c-primary);
  background: var(--c-primary-dim);
  font-size: 0.75rem;
}

.selection-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  color: var(--c-primary);
}

.selection-count {
  flex: 1;
  font-weight: 600;
}

.selection-items {
  max-height: 200px;
  overflow-y: auto;
  padding: 0 12px 6px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.selection-item {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 3px 8px;
  background: var(--bg-card, rgba(0, 0, 0, 0.15));
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.08));
  border-radius: 4px;
  color: var(--c-text-main);
}

.selection-item.expanded {
  background: var(--bg-card, rgba(0, 0, 0, 0.22));
}

.selection-item-header {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.selection-page {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.expand-icon {
  font-size: 16px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.selection-expanded {
  padding: 6px 0 4px;
  border-top: 1px solid var(--c-border, rgba(255, 255, 255, 0.06));
  margin-top: 4px;
}

.quote-full-text {
  font-size: 0.75rem;
  line-height: 1.4;
  color: var(--c-text-main);
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 120px;
  overflow-y: auto;
  margin-bottom: 4px;
}

.quote-markdown-table {
  white-space: normal;
  max-height: 200px;
}

.quote-markdown-table :deep(table) {
  font-size: 0.7rem;
  border-collapse: collapse;
  width: 100%;
}
.quote-markdown-table :deep(th),
.quote-markdown-table :deep(td) {
  border: 1px solid var(--c-border);
  padding: 2px 6px;
  font-size: 0.7rem;
}
.quote-markdown-table :deep(th) {
  background: rgba(255,255,255,0.05);
}

.quote-action-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.selection-markdown-preview {
  font-size: 0.7rem;
  max-height: 60px;
  overflow: hidden;
}
.selection-markdown-preview :deep(table) {
  font-size: 0.65rem;
  border-collapse: collapse;
}
.selection-markdown-preview :deep(th),
.selection-markdown-preview :deep(td) {
  border: 1px solid var(--c-border);
  padding: 1px 4px;
}

.quote-edit-trigger {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 0.7rem;
  color: var(--c-primary);
  background: none;
  border: none;
  cursor: pointer;
  padding: 2px 4px;
  border-radius: 3px;
}

.quote-edit-trigger:hover {
  background: rgba(0, 242, 255, 0.1);
}

.quote-edit-trigger .material-symbols-outlined {
  font-size: 13px;
}

.quote-edit-textarea {
  width: 100%;
  font-size: 0.75rem;
  line-height: 1.4;
  color: var(--c-text-main);
  background: var(--bg-main, rgba(0, 0, 0, 0.2));
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.15));
  border-radius: 4px;
  padding: 6px;
  resize: vertical;
  font-family: inherit;
}

.quote-edit-textarea:focus {
  outline: none;
  border-color: var(--c-primary);
}

.quote-edit-actions {
  display: flex;
  gap: 6px;
  margin-top: 4px;
}

.quote-edit-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 0.7rem;
  padding: 2px 8px;
  border-radius: 4px;
  border: none;
  cursor: pointer;
}

.quote-edit-btn .material-symbols-outlined {
  font-size: 13px;
}

.quote-edit-btn.save {
  background: var(--c-primary);
  color: #000;
}

.quote-edit-btn.cancel {
  background: rgba(255, 255, 255, 0.1);
  color: var(--c-text-muted);
}

.selection-header .material-symbols-outlined {
  font-size: 14px;
  flex-shrink: 0;
}

.selection-text {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-style: italic;
}

.selection-clear,
.selection-locate {
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 50%;
  flex-shrink: 0;
  transition: all 0.12s ease;
}

.selection-locate:hover {
  background: rgba(0, 200, 255, 0.15);
  color: var(--c-primary, #00c8ff);
}

.selection-locate .material-symbols-outlined {
  font-size: 12px;
}

.selection-img-icon {
  font-size: 14px;
  color: var(--c-primary);
  flex-shrink: 0;
}

.quote-region-image {
  max-width: 100%;
  max-height: 150px;
  border-radius: 4px;
  border: 1px solid var(--c-border);
  margin-bottom: 6px;
  object-fit: contain;
}

.selection-remove {
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 50%;
  flex-shrink: 0;
  transition: all 0.12s ease;
}

.selection-clear:hover,
.selection-remove:hover {
  background: rgba(255, 62, 62, 0.2);
  color: var(--c-alert, #ff3e3e);
}

.selection-clear .material-symbols-outlined,
.selection-remove .material-symbols-outlined {
  font-size: 12px;
}

.input-row {
  display: flex;
  gap: 6px;
  align-items: flex-end;
  padding: 10px 12px;
}

.attach-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  height: 32px;
  min-width: 32px;
  padding: 0 4px;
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

.attach-btn.active {
  color: var(--c-primary);
}

.attach-btn.active:hover:not(:disabled) {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

/* User message image thumbnails */
.user-images {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 6px;
}

.user-image-thumb {
  width: 120px;
  height: 120px;
  border-radius: 10px;
  overflow: hidden;
  cursor: zoom-in;
  border: 2px solid rgba(255, 255, 255, 0.12);
  transition: border-color 0.15s ease, transform 0.15s ease;
  flex-shrink: 0;
}

.user-image-thumb:hover {
  border-color: rgba(255, 255, 255, 0.35);
  transform: scale(1.03);
}

.user-image-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

/* User message file cards */
.user-files {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.user-file-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 10px;
  max-width: 280px;
  transition: background 0.15s ease;
}

.user-file-card:hover {
  background: rgba(255, 255, 255, 0.14);
}

.ufc-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  flex-shrink: 0;
}

.ufc-icon.icon-pdf {
  background: rgba(239, 68, 68, 0.15);
  color: #f87171;
}

.ufc-icon.icon-image {
  background: rgba(139, 92, 246, 0.15);
  color: #a78bfa;
}

.ufc-icon.icon-code {
  background: rgba(59, 130, 246, 0.15);
  color: #60a5fa;
}

.ufc-icon.icon-default {
  background: rgba(255, 255, 255, 0.1);
  color: rgba(255, 255, 255, 0.65);
}

.ufc-icon .material-symbols-outlined {
  font-size: 20px;
}

.ufc-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}

.ufc-name {
  font-size: 0.78rem;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: inherit;
}

.ufc-size {
  font-size: 0.65rem;
  opacity: 0.6;
  margin-top: 1px;
}

/* Image lightbox (user attachment preview) */
.user-image-lightbox {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.88);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10000;
  cursor: zoom-out;
}

.user-image-lightbox img {
  max-width: 90vw;
  max-height: 90vh;
  object-fit: contain;
  border-radius: 8px;
}

/* Light theme overrides for user attachments */
[data-theme="light"] .user-image-thumb {
  border-color: rgba(0, 0, 0, 0.08);
}

[data-theme="light"] .user-image-thumb:hover {
  border-color: rgba(0, 0, 0, 0.2);
}

[data-theme="light"] .user-file-card {
  background: rgba(0, 0, 0, 0.04);
  border-color: rgba(0, 0, 0, 0.08);
}

[data-theme="light"] .user-file-card:hover {
  background: rgba(0, 0, 0, 0.08);
}

[data-theme="light"] .ufc-icon.icon-default {
  background: rgba(0, 0, 0, 0.06);
  color: rgba(0, 0, 0, 0.5);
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

/* Input height resizer - matches SplitPane style */
.input-resizer {
  height: 4px;
  cursor: ns-resize;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
}

.input-resizer .resizer-line {
  width: 100%;
  height: 1px;
  background: var(--c-border, rgba(255, 255, 255, 0.1));
  transition: background-color 0.15s ease;
}

.input-resizer:hover .resizer-line,
.input-resizer:active .resizer-line {
  background: var(--c-primary, #00f2ff);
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

/* Clear Confirmation Dialog */
.dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10001;
}

.clear-dialog {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 24px;
  width: 320px;
  text-align: center;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.dialog-icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 179, 71, 0.12);
  border-radius: 50%;
}

.dialog-icon .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-warning, #ffb347);
}

.dialog-title {
  margin: 0 0 8px;
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main, #e6e6e6);
}

.dialog-message {
  margin: 0 0 20px;
  font-size: 0.85rem;
  color: var(--c-text-muted, #6b7280);
  line-height: 1.5;
}

.dialog-actions {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.btn-cancel,
.btn-confirm {
  padding: 8px 20px;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  border: none;
  transition: all 0.15s ease;
}

.btn-cancel {
  background: var(--bg-panel-hover);
  color: var(--c-text-main, #e6e6e6);
}

.btn-cancel:hover {
  opacity: 0.8;
}

.btn-confirm {
  background: var(--c-warning, #ffb347);
  color: var(--bg-main, #0a0e14);
}

.btn-confirm:hover {
  background: #e6a240;
}

/* Modal transition */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-active .clear-dialog,
.modal-leave-active .clear-dialog {
  transition: transform 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .clear-dialog {
  transform: scale(0.9);
}

.modal-leave-to .clear-dialog {
  transform: scale(0.95);
}

/* Message selections rendering */
.message-selections {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 8px;
}

.message-selection-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  background: var(--bg-panel, rgba(20, 26, 35, 0.7));
  border-left: 3px solid var(--c-primary, #00F2FF);
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.2s;
}

.message-selection-item:hover {
  background: var(--bg-panel-hover, rgba(30, 40, 50, 0.85));
}

.selection-page-badge {
  font-size: 0.65rem;
  font-weight: 600;
  color: var(--c-primary, #00F2FF);
  white-space: nowrap;
}

.selection-preview {
  font-size: 0.75rem;
  color: var(--c-text-muted, #94A3B8);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.selection-thumbnail {
  max-width: 120px;
  max-height: 60px;
  border-radius: 4px;
  border: 1px solid var(--c-border, rgba(255,255,255,0.15));
}

/* Knowledge Base Citations */
.kb-badge {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: 0.65rem;
  padding: 1px 6px;
  background: rgba(142, 68, 173, 0.12);
  color: #8e44ad;
  border-radius: 4px;
  font-weight: 600;
  line-height: 1.4;
}

.kb-citations {
  margin-top: 8px;
  padding: 0;
  background: var(--bg-panel, rgba(255,255,255,0.03));
  border: 1px solid var(--c-border, rgba(255,255,255,0.1));
  border-left: 3px solid #8e44ad;
  border-radius: 8px;
  font-size: 12px;
  overflow: hidden;
}

.kb-citations-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  font-weight: 600;
  color: var(--c-text-secondary);
  font-size: 11px;
  cursor: pointer;
  user-select: none;
  transition: background 0.15s ease;
}

.kb-citations-header:hover {
  background: var(--bg-main);
}

.kb-cite-count {
  font-size: 0.65rem;
  padding: 1px 5px;
  background: rgba(142, 68, 173, 0.12);
  color: #8e44ad;
  border-radius: 4px;
  font-weight: 600;
}

.kb-cite-chevron {
  font-size: 18px;
  color: var(--c-text-muted);
  margin-left: auto;
  transition: transform 0.2s ease;
}

.kb-cite-chevron.expanded {
  transform: rotate(180deg);
}

.kb-citations-body {
  border-top: 1px solid var(--c-border, rgba(255,255,255,0.06));
  max-height: 300px;
  overflow-y: auto;
}

.kb-citations-header .material-symbols-outlined:first-child {
  font-size: 14px;
}

.kb-citation-item {
  padding: 6px 10px;
  border-top: 1px solid var(--c-border, rgba(255,255,255,0.06));
  transition: background 0.3s ease;
}

.kb-citation-item:first-of-type {
  border-top: none;
}

.kb-citation-item.kb-cite-highlight {
  background: rgba(142, 68, 173, 0.15);
}

.kb-cite-number {
  font-weight: 700;
  color: #8e44ad;
  font-size: 11px;
  flex-shrink: 0;
}

.kb-cite-source {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--c-text-main);
  font-weight: 500;
  margin-bottom: 2px;
}

.kb-cite-source .material-symbols-outlined {
  font-size: 14px;
  color: var(--c-text-muted);
}

.kb-cite-page {
  color: var(--c-text-muted);
  font-size: 11px;
}

.kb-cite-score {
  margin-left: auto;
  color: var(--c-primary);
  font-size: 11px;
  font-weight: 600;
}

.kb-cite-snippet {
  color: var(--c-text-secondary);
  font-size: 11px;
  line-height: 1.4;
  max-height: 40px;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

/* Citation collapse transition */
.kc-slide-enter-active,
.kc-slide-leave-active {
  transition: max-height 0.25s ease, opacity 0.2s ease;
  overflow: hidden;
}
.kc-slide-enter-from,
.kc-slide-leave-to {
  max-height: 0;
  opacity: 0;
}
.kc-slide-enter-to,
.kc-slide-leave-from {
  max-height: 300px;
  opacity: 1;
}

/* ── Message Quote Popup ─────────────────────────────────────────── */
.msg-quote-badge {
  display: inline-flex !important;
  align-items: center;
  gap: 0;
}
.msg-quote-badge .material-symbols-outlined {
  font-size: 12px;
}
.selection-item.is-message-quote .selection-item-header {
  border-left: 2px solid rgba(168, 130, 255, 0.5);
}

/* Quote popup transitions */
.quote-popup-enter-active {
  transition: opacity 0.12s ease, transform 0.12s ease;
}
.quote-popup-leave-active {
  transition: opacity 0.08s ease, transform 0.08s ease;
}
.quote-popup-enter-from,
.quote-popup-leave-to {
  opacity: 0;
  transform: translate(-50%, 0) scale(0.9);
}
</style>

<!-- Global styles for theme handling -->
<style>
[data-theme="light"] .dialog-overlay {
  background: transparent !important;
}

/* Light theme: make attach/context buttons more visible */
[data-theme="light"] .attach-btn:not(.active) {
  color: #1F2937;
}

/* Tool Approval - 内联在输入框上方，从底部展开 */
.approval-inline {
  padding: 8px 12px;
  border-top: 1px solid var(--c-border, rgba(255, 255, 255, 0.1));
  background: var(--bg-main, #0b0e14);
}

.approval-expand-enter-active {
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
}

.approval-expand-leave-active {
  transition: all 0.15s cubic-bezier(0.4, 0, 1, 1);
}

.approval-expand-enter-from {
  opacity: 0;
  max-height: 0;
  padding-top: 0;
  padding-bottom: 0;
  overflow: hidden;
}

.approval-expand-leave-to {
  opacity: 0;
  max-height: 0;
  padding-top: 0;
  padding-bottom: 0;
  overflow: hidden;
}

/* Context dropdown button */
.context-dropdown-wrap {
  position: relative;
}

.context-menu {
  position: fixed;
  background: var(--bg-card, #1a1e26);
  border: 1px solid var(--c-border, rgba(255,255,255,0.12));
  border-radius: 8px;
  padding: 4px;
  min-width: 150px;
  box-shadow: 0 8px 24px rgba(0,0,0,0.4);
  z-index: 10002;
}

.context-menu-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 5px;
  font-size: 0.8rem;
  color: var(--c-text-main, #e6e6e6);
  cursor: pointer;
  transition: background 0.12s ease;
  white-space: nowrap;
}

.context-menu-item:hover {
  background: var(--c-primary-dim, rgba(0,242,255,0.08));
}

.context-menu-item.active {
  background: var(--c-primary-dim, rgba(0,242,255,0.12));
  color: var(--c-primary, #00f2ff);
}

.context-menu-item .material-symbols-outlined {
  font-size: 16px;
}

.context-menu-item.has-input {
  cursor: default;
}

.ctx-page-input {
  width: 3em;
  padding: 2px 4px;
  border: 1px solid var(--c-border, rgba(255,255,255,0.15));
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-main, #eee);
  font-size: 0.8rem;
  text-align: center;
  outline: none;
  -moz-appearance: textfield;
}

.ctx-page-input::-webkit-inner-spin-button,
.ctx-page-input::-webkit-outer-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.ctx-page-input:focus {
  border-color: var(--c-primary, #00f2ff);
}

.ctx-range-hint {
  font-size: 0.7rem;
  color: var(--c-text-muted, #888);
  white-space: nowrap;
}

.ctx-arrow-btns {
  display: flex;
  flex-direction: column;
  gap: 0;
  margin-left: -2px;
}

.ctx-arrow-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 12px;
  font-size: 8px;
  line-height: 1;
  background: transparent;
  border: 1px solid var(--c-border, rgba(255,255,255,0.15));
  color: var(--c-text-muted, #888);
  cursor: pointer;
  padding: 0;
  border-radius: 2px;
  transition: all 0.1s ease;
}

.ctx-arrow-btn:hover {
  background: var(--c-primary-dim, rgba(0,242,255,0.12));
  color: var(--c-primary, #00f2ff);
  border-color: var(--c-primary, #00f2ff);
}

/* Context menu transitions */
.ctx-menu-enter-active {
  transition: all 0.15s cubic-bezier(0.4, 0, 0.2, 1);
}
.ctx-menu-leave-active {
  transition: all 0.1s cubic-bezier(0.4, 0, 1, 1);
}
.ctx-menu-enter-from,
.ctx-menu-leave-to {
  opacity: 0;
  transform: translateY(4px) scale(0.95);
}

/* Light theme fixes for context menu and dropdown */
[data-theme="light"] .context-menu {
  background: #ffffff;
  border: 1px solid #d1d5db;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12), 0 1px 4px rgba(0, 0, 0, 0.08);
}

[data-theme="light"] .context-menu-item {
  color: #1f2937;
}

[data-theme="light"] .context-menu-item:hover {
  background: #f3f4f6;
}

[data-theme="light"] .context-menu-item.active {
  background: #e0f2fe;
  color: #0284c7;
}

[data-theme="light"] .ctx-page-input {
  border-color: #d1d5db;
  color: #1f2937;
}

[data-theme="light"] .ctx-page-input:focus {
  border-color: #0284c7;
}

[data-theme="light"] .ctx-range-hint {
  color: #6b7280;
}

[data-theme="light"] .context-dropdown-wrap .attach-btn.active {
  color: #0284c7;
}

/* Header overflow dropdown (teleported to body) */
.header-overflow-dropdown {
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 10000;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.header-overflow-dropdown .overflow-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  border-radius: 6px;
}

.header-overflow-dropdown .overflow-label {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--c-text-muted);
  white-space: nowrap;
  min-width: 52px;
}

.header-overflow-dropdown .overflow-label .material-symbols-outlined {
  font-size: 16px;
}

.header-overflow-dropdown .overflow-item .selector-select {
  flex: 1;
  max-width: none;
}

.header-overflow-dropdown .overflow-item .selector-icon {
  display: none;
}

.header-overflow-dropdown .overflow-btn-label {
  font-size: 12px;
  color: var(--c-text);
  margin-left: 4px;
}

/* ── Quote Selection Popup (teleported to body) ─────────────────── */
.quote-selection-popup {
  position: fixed;
  z-index: 10003;
  transform: translate(-50%, -100%);
  pointer-events: auto;
}

.quote-popup-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 12px;
  border: 1px solid var(--c-border, rgba(255,255,255,0.15));
  border-radius: 6px;
  background: var(--bg-card, #1a1e26);
  color: var(--c-text-main, #e6e6e6);
  font-size: 12px;
  cursor: pointer;
  box-shadow: 0 4px 16px rgba(0,0,0,0.35);
  transition: background 0.12s ease, border-color 0.12s ease;
  white-space: nowrap;
}

.quote-popup-btn:hover {
  background: var(--c-primary-dim, rgba(168,130,255,0.12));
  border-color: rgba(168,130,255,0.4);
  color: #a882ff;
}

.quote-popup-btn .material-symbols-outlined {
  font-size: 15px;
}

[data-theme="light"] .quote-popup-btn {
  background: #ffffff;
  border-color: #d1d5db;
  color: #374151;
  box-shadow: 0 2px 8px rgba(0,0,0,0.1);
}

[data-theme="light"] .quote-popup-btn:hover {
  background: #f3f0ff;
  border-color: #a882ff;
  color: #7c3aed;
}

/* Quote popup transitions */
.quote-popup-enter-active {
  transition: opacity 0.12s ease, transform 0.12s ease;
}
.quote-popup-leave-active {
  transition: opacity 0.08s ease;
}
.quote-popup-enter-from {
  opacity: 0;
  transform: translate(-50%, -100%) scale(0.9);
}
.quote-popup-leave-to {
  opacity: 0;
}
</style>
