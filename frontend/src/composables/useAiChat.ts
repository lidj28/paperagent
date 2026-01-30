/**
 * useAiChat Composable
 * Vue composable for AI chat with streaming, middleware, and block-based messages
 * Inspired by Cherry-Studio's chat architecture
 */

import { ref, shallowRef, computed, watch, type Ref } from 'vue'
import type { Provider, Model } from '@/types/provider'
import type {
  Message,
  MessageBlock,
  TextBlock,
  ThinkingBlock,
  ToolCallBlock,
  TokenUsage,
} from '@/types/message'
import { MessageBlockType, createTextBlock, createThinkingBlock } from '@/types/message'
import type { Tool, ToolCall } from '@/types/tool'
import { useProvidersStore } from '@/stores/providers'
import {
  AiService,
  type AiRequest,
  type AiResponse,
  type StreamChunk,
  type AiMessage,
  type KnowledgeRetriever,
  type WebSearcher,
  type ToolExecutor,
} from '@/services/ai'

// ==================== Types ====================

export interface UseAiChatOptions {
  /** Session ID for this chat */
  sessionId?: string
  /** Initial messages */
  initialMessages?: Message[]
  /** System prompt */
  systemPrompt?: string
  /** Temperature (0-2) */
  temperature?: number
  /** Max tokens */
  maxTokens?: number
  /** Enable smooth streaming animation */
  smoothStreaming?: boolean
  /** Characters per frame for smooth streaming */
  charsPerFrame?: number
  /** Available tools */
  tools?: Tool[]
  /** Knowledge retriever for RAG */
  knowledgeRetriever?: KnowledgeRetriever
  /** Knowledge base IDs */
  knowledgeBaseIds?: string[]
  /** Web searcher */
  webSearcher?: WebSearcher
  /** Enable web search */
  webSearchEnabled?: boolean
  /** Tool executor */
  toolExecutor?: ToolExecutor
  /** Callbacks */
  onChunk?: (chunk: StreamChunk) => void
  onToolCall?: (toolCall: ToolCall) => void
  onError?: (error: Error) => void
  onComplete?: (response: AiResponse) => void
}

export interface ChatState {
  messages: Message[]
  isStreaming: boolean
  isThinking: boolean
  currentMessageId: string | null
  error: string | null
}

// ==================== Composable ====================

export function useAiChat(options: UseAiChatOptions = {}) {
  // State
  const sessionId = ref(options.sessionId || crypto.randomUUID())
  const messages = shallowRef<Message[]>(options.initialMessages || [])
  const isStreaming = ref(false)
  const isThinking = ref(false)
  const currentMessageId = ref<string | null>(null)
  const error = ref<string | null>(null)
  const abortController = shallowRef<AbortController | null>(null)

  // Stores
  const providersStore = useProvidersStore()

  // AI Service
  const aiService = new AiService({
    enableLogging: import.meta.env.DEV,
    enableRetry: true,
    maxRetries: 2,
    smoothStreaming: options.smoothStreaming ?? true,
    charsPerFrame: options.charsPerFrame ?? 5,
  })

  // Computed
  const currentProvider = computed(() => providersStore.currentProvider)
  const currentModel = computed(() => providersStore.currentModel)
  const hasMessages = computed(() => messages.value.length > 0)
  const lastMessage = computed(() => messages.value[messages.value.length - 1])

  // ==================== Message Helpers ====================

  function createMessage(role: 'user' | 'assistant' | 'system', content: string): Message {
    const now = new Date().toISOString()
    return {
      id: crypto.randomUUID(),
      sessionId: sessionId.value,
      role,
      blocks: content ? [createTextBlock(content)] : [],
      status: 'complete',
      content,
      createdAt: now,
      updatedAt: now,
    }
  }

  function createStreamingMessage(): Message {
    const now = new Date().toISOString()
    const msgId = crypto.randomUUID()
    currentMessageId.value = msgId
    return {
      id: msgId,
      sessionId: sessionId.value,
      role: 'assistant',
      blocks: [],
      status: 'streaming',
      content: '',
      createdAt: now,
      updatedAt: now,
    }
  }

  function updateMessage(id: string, updates: Partial<Message>) {
    messages.value = messages.value.map(m =>
      m.id === id ? { ...m, ...updates, updatedAt: new Date().toISOString() } : m
    )
  }

  function addBlock(messageId: string, block: MessageBlock) {
    const msg = messages.value.find(m => m.id === messageId)
    if (msg) {
      updateMessage(messageId, {
        blocks: [...msg.blocks, block],
      })
    }
  }

  function updateLastBlock(messageId: string, updates: Partial<MessageBlock>) {
    const msg = messages.value.find(m => m.id === messageId)
    if (msg && msg.blocks.length > 0) {
      const blocks = [...msg.blocks]
      const lastBlock = blocks[blocks.length - 1]
      blocks[blocks.length - 1] = { ...lastBlock, ...updates }
      updateMessage(messageId, { blocks })
    }
  }

  // ==================== Convert Messages ====================

  function convertToAiMessages(msgs: Message[]): AiMessage[] {
    return msgs.map(msg => {
      // Simple text content
      const textBlocks = msg.blocks.filter(
        (b): b is TextBlock => b.type === MessageBlockType.TEXT
      )
      const content = textBlocks.map(b => b.content).join('\n')

      return {
        role: msg.role,
        content,
      }
    })
  }

  // ==================== Send Message ====================

  async function sendMessage(content: string) {
    if (!currentProvider.value || !currentModel.value) {
      error.value = 'No provider or model selected'
      return
    }

    if (isStreaming.value) {
      return
    }

    error.value = null
    isStreaming.value = true

    // Add user message
    const userMessage = createMessage('user', content)
    messages.value = [...messages.value, userMessage]

    // Create streaming assistant message
    const assistantMessage = createStreamingMessage()
    messages.value = [...messages.value, assistantMessage]

    // Create abort controller
    abortController.value = new AbortController()

    try {
      // Build request
      const request: Omit<AiRequest, 'provider' | 'model'> = {
        messages: convertToAiMessages(messages.value.slice(0, -1)), // Exclude streaming message
        temperature: options.temperature,
        maxTokens: options.maxTokens,
        systemPrompt: options.systemPrompt,
        tools: options.tools,
        knowledgeBaseIds: options.knowledgeBaseIds,
        webSearchEnabled: options.webSearchEnabled,
        signal: abortController.value.signal,
      }

      // Current text block for accumulating content
      let currentTextBlock: TextBlock | null = null
      let currentThinkingBlock: ThinkingBlock | null = null
      let accumulatedContent = ''

      // Stream response
      const response = await aiService.stream(
        currentProvider.value,
        currentModel.value,
        request,
        (chunk: StreamChunk) => {
          options.onChunk?.(chunk)

          switch (chunk.type) {
            case 'text':
              accumulatedContent += chunk.content || ''
              if (!currentTextBlock) {
                currentTextBlock = createTextBlock('', 'streaming')
                addBlock(assistantMessage.id, currentTextBlock)
              }
              currentTextBlock.content = accumulatedContent
              updateLastBlock(assistantMessage.id, {
                content: accumulatedContent,
              })
              // Also update message content
              updateMessage(assistantMessage.id, { content: accumulatedContent })
              break

            case 'thinking':
              isThinking.value = true
              if (!currentThinkingBlock) {
                currentThinkingBlock = createThinkingBlock('')
                addBlock(assistantMessage.id, currentThinkingBlock)
              }
              currentThinkingBlock.content += chunk.content || ''
              updateLastBlock(assistantMessage.id, {
                content: currentThinkingBlock.content,
              })
              break

            case 'tool_call':
              if (chunk.toolCall) {
                const toolCallBlock: ToolCallBlock = {
                  id: crypto.randomUUID(),
                  type: MessageBlockType.TOOL_CALL,
                  toolName: chunk.toolCall.toolName || '',
                  toolId: chunk.toolCall.toolId || chunk.toolCall.id || '',
                  arguments: (chunk.toolCall.arguments || {}) as Record<string, unknown>,
                  status: 'streaming',
                  createdAt: Date.now(),
                }
                addBlock(assistantMessage.id, toolCallBlock)
                options.onToolCall?.(chunk.toolCall as ToolCall)
              }
              break

            case 'error':
              error.value = chunk.error || 'Unknown error'
              options.onError?.(new Error(chunk.error))
              break

            case 'usage':
              updateMessage(assistantMessage.id, {
                usage: chunk.usage as TokenUsage,
              })
              break

            case 'done':
              // Finalize blocks
              if (currentTextBlock) {
                updateLastBlock(assistantMessage.id, { status: 'complete' })
              }
              if (currentThinkingBlock) {
                isThinking.value = false
              }
              break
          }
        }
      )

      // Update message status
      updateMessage(assistantMessage.id, {
        status: 'complete',
        usage: response.usage,
      })

      options.onComplete?.(response)

    } catch (e) {
      if (e instanceof Error && e.name === 'AbortError') {
        error.value = 'Request cancelled'
        updateMessage(assistantMessage.id, { status: 'cancelled' })
      } else {
        const err = e instanceof Error ? e : new Error(String(e))
        error.value = err.message
        updateMessage(assistantMessage.id, { status: 'error' })
        options.onError?.(err)
      }
    } finally {
      isStreaming.value = false
      isThinking.value = false
      currentMessageId.value = null
      abortController.value = null
    }
  }

  // ==================== Regenerate ====================

  async function regenerate() {
    if (messages.value.length < 2) return

    // Remove last assistant message
    const lastMsg = messages.value[messages.value.length - 1]
    if (lastMsg.role === 'assistant') {
      messages.value = messages.value.slice(0, -1)
    }

    // Get last user message content
    const lastUserMsg = messages.value[messages.value.length - 1]
    if (lastUserMsg.role === 'user') {
      const textBlocks = lastUserMsg.blocks.filter(
        (b): b is TextBlock => b.type === MessageBlockType.TEXT
      )
      const content = textBlocks.map(b => b.content).join('\n')

      // Remove user message and resend
      messages.value = messages.value.slice(0, -1)
      await sendMessage(content)
    }
  }

  // ==================== Cancel ====================

  function cancel() {
    if (abortController.value) {
      abortController.value.abort()
      abortController.value = null
    }
  }

  // ==================== Clear ====================

  function clearMessages() {
    messages.value = []
    error.value = null
    currentMessageId.value = null
  }

  // ==================== Edit Message ====================

  async function editMessage(messageId: string, newContent: string) {
    const index = messages.value.findIndex(m => m.id === messageId)
    if (index === -1) return

    const msg = messages.value[index]
    if (msg.role !== 'user') return

    // Remove all messages after this one
    messages.value = messages.value.slice(0, index)

    // Resend with new content
    await sendMessage(newContent)
  }

  // ==================== Return ====================

  return {
    // State
    sessionId,
    messages,
    isStreaming,
    isThinking,
    currentMessageId,
    error,

    // Computed
    currentProvider,
    currentModel,
    hasMessages,
    lastMessage,

    // Actions
    sendMessage,
    regenerate,
    cancel,
    clearMessages,
    editMessage,

    // Message helpers
    createMessage,
    updateMessage,
  }
}

// ==================== Type Exports ====================

export type UseAiChatReturn = ReturnType<typeof useAiChat>
