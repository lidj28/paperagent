/**
 * useChat Composable
 * Unified chat interface integrating all services:
 * - Skills (prompt templates, variables)
 * - Tools (execution, approval)
 * - Knowledge Base (RAG search)
 * - Web Search (intent analysis)
 * - Messages (streaming, blocks)
 * - AiService (direct provider calls)
 */
import { ref, computed, watch, shallowRef, type Ref } from 'vue'
import { useMessagesStore } from '@/stores/messages'
import { useSkillsStore } from '@/stores/skills'
import { useToolsStore } from '@/stores/tools'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useProvidersStore } from '@/stores/providers'
import { getWebSearchService } from '@/services/websearch'
import { getAiService, type StreamChunk, type ReasoningEffort, type ThinkingOptions } from '@/services/ai'
import type { ChatSession, TokenUsage } from '@/types/message'
import type { Skill } from '@/types/skill'
import type { ToolCall } from '@/types/tool'
import type { RAGResult } from '@/types/knowledge'
import type { SearchResult } from '@/types/websearch'
import { createUserMessage } from '@/types/message'

export interface UseChatOptions {
  /** Auto-load messages on session change */
  autoLoadMessages?: boolean
  /** Enable web search */
  enableWebSearch?: boolean
  /** Enable knowledge base */
  enableKnowledge?: boolean
  /** Enable tool execution */
  enableTools?: boolean
  /** Custom API endpoint (for backend mode) */
  apiEndpoint?: string
  /** Use direct AI service instead of backend API */
  useDirectAi?: boolean
}

export interface ChatState {
  isStreaming: boolean
  isSearching: boolean
  isThinking: boolean
  isPaused: boolean
  error: string | null
}

export interface SendOptions {
  /** Override skill for this message */
  skillId?: string
  /** Skill variables */
  variables?: Record<string, string>
  /** Force web search */
  forceWebSearch?: boolean
  /** Skip web search */
  skipWebSearch?: boolean
  /** Knowledge base IDs to search */
  knowledgeBaseIds?: string[]
  /** Additional context */
  context?: string
  /** Abort signal */
  signal?: AbortSignal
  /** Enable web search for this message */
  webSearch?: boolean
  /** Knowledge base IDs to use */
  knowledge?: string[]
  /**
   * Thinking/reasoning options
   * - true: enable with default effort
   * - ThinkingOptions: enable with specific settings
   */
  thinking?: boolean | ThinkingOptions
}

// Re-export for convenience
export type { ReasoningEffort, ThinkingOptions }

type ChatEventType =
  | 'message:sent'
  | 'message:received'
  | 'stream:start'
  | 'stream:chunk'
  | 'stream:end'
  | 'search:start'
  | 'search:done'
  | 'thinking:start'
  | 'thinking:end'
  | 'tool:call'
  | 'tool:result'
  | 'artifact:create'
  | 'artifact:update'
  | 'file:generated'
  | 'code:output'
  | 'error'

type ChatEventHandler = (data: unknown) => void

export function useChat(sessionId: Ref<string | null>, options: UseChatOptions = {}) {
  const {
    autoLoadMessages = true,
    enableWebSearch = true,
    enableKnowledge = true,
    enableTools = true,
    apiEndpoint = '/api/pdf-chat/sessions',
    useDirectAi = false,
  } = options

  // Stores
  const messagesStore = useMessagesStore()
  const skillsStore = useSkillsStore()
  const toolsStore = useToolsStore()
  const knowledgeStore = useKnowledgeStore()
  const providersStore = useProvidersStore()

  // State
  const state = ref<ChatState>({
    isStreaming: false,
    isSearching: false,
    isThinking: false,
    isPaused: false,
    error: null,
  })

  const abortController = shallowRef<AbortController | null>(null)
  const currentMessageId = ref<string | null>(null)
  const lastSearchResults = shallowRef<SearchResult[]>([])
  const lastRAGResults = shallowRef<RAGResult[]>([])
  const pendingToolCalls = ref<ToolCall[]>([])
  const tokenUsage = ref<TokenUsage | null>(null)

  // Event system
  const listeners = new Map<ChatEventType, Set<ChatEventHandler>>()

  function emit(event: ChatEventType, data?: unknown): void {
    listeners.get(event)?.forEach((fn) => fn(data))
  }

  function on(event: ChatEventType, handler: ChatEventHandler): () => void {
    if (!listeners.has(event)) listeners.set(event, new Set())
    listeners.get(event)!.add(handler)
    return () => listeners.get(event)?.delete(handler)
  }

  // Computed
  const currentSession = computed(() => {
    if (!sessionId.value) return null
    return messagesStore.getSession(sessionId.value)
  })

  const messages = computed(() => {
    if (!sessionId.value) return []
    return messagesStore.getMessagesForSession(sessionId.value)
  })

  const activeSkill = computed(() => skillsStore.activeSkill)

  const canSend = computed(
    () => !state.value.isStreaming && !state.value.isPaused && sessionId.value !== null
  )

  // Session management
  function createSession(
    data: Omit<ChatSession, 'id' | 'createdAt' | 'messageCount'>
  ): ChatSession {
    const session = messagesStore.createSession(data)
    return session
  }

  function switchSession(newSessionId: string): void {
    sessionId.value = newSessionId
    messagesStore.setActiveSession(newSessionId)
  }

  // Load messages when session changes
  watch(
    sessionId,
    async (newId) => {
      if (newId && autoLoadMessages) {
        messagesStore.setActiveSession(newId)
        await loadMessages()
      }
    },
    { immediate: true }
  )

  async function loadMessages(): Promise<void> {
    if (!sessionId.value) return

    try {
      const response = await fetch(`${apiEndpoint}/${sessionId.value}/messages`)
      if (response.ok) {
        const data = await response.json()
        // Sync with store
        for (const msg of data.messages || []) {
          if (!messagesStore.getMessage(msg.id)) {
            messagesStore.addMessage({
              ...msg,
              blocks: msg.blocks || [],
            })
          }
        }
      }
    } catch (e) {
      console.error('Failed to load messages:', e)
    }
  }

  // Web search
  async function performWebSearch(query: string): Promise<SearchResult[]> {
    if (!enableWebSearch) return []

    state.value.isSearching = true
    emit('search:start', { query })

    try {
      const service = getWebSearchService()
      const response = await service.search({ query })
      lastSearchResults.value = response.results
      emit('search:done', { results: response.results })
      return response.results
    } catch (e) {
      console.error('Web search failed:', e)
      return []
    } finally {
      state.value.isSearching = false
    }
  }

  // Knowledge base search
  async function performRAGSearch(
    query: string,
    baseIds: string[]
  ): Promise<RAGResult[]> {
    if (!enableKnowledge || baseIds.length === 0) return []

    try {
      const results = await knowledgeStore.search({
        query,
        baseIds,
        topK: 5,
        threshold: 0.5,
      })
      lastRAGResults.value = results.results
      return results.results
    } catch (e) {
      console.error('RAG search failed:', e)
      return []
    }
  }

  // Build context from search results
  function buildContext(
    searchResults: SearchResult[],
    ragResults: RAGResult[],
    skill?: Skill,
    variables?: Record<string, string>
  ): string {
    const parts: string[] = []

    // Skill system prompt
    if (skill) {
      const systemPrompt = skillsStore.buildSystemPrompt(skill.id, variables)
      if (systemPrompt) parts.push(systemPrompt)
    }

    // Web search context
    if (searchResults.length > 0) {
      parts.push('\n## Web Search Results:\n')
      searchResults.slice(0, 5).forEach((r, i) => {
        parts.push(`[${i + 1}] ${r.title}\n${r.snippet}\nSource: ${r.url}\n`)
      })
    }

    // RAG context
    if (ragResults.length > 0) {
      parts.push('\n## Knowledge Base Context:\n')
      ragResults.forEach((r, i) => {
        parts.push(`[${i + 1}] ${r.content}\nSource: ${r.source}\n`)
      })
    }

    return parts.join('\n')
  }

  // Main send function
  async function send(content: string, sendOptions: SendOptions = {}): Promise<void> {
    if (!sessionId.value || !canSend.value) return

    const {
      skillId,
      variables = {},
      forceWebSearch = false,
      skipWebSearch = false,
      knowledgeBaseIds = [],
      context: additionalContext,
      signal,
      thinking,
    } = sendOptions

    // Reset state
    state.value = {
      isStreaming: true,
      isSearching: false,
      isThinking: false,
      isPaused: false,
      error: null,
    }
    tokenUsage.value = null
    pendingToolCalls.value = []

    // Create abort controller
    abortController.value = new AbortController()
    const mergedSignal = signal || abortController.value.signal

    // Get skill
    const skill = skillId ? skillsStore.getSkill(skillId) : activeSkill.value
    if (skill) {
      skillsStore.recordUsage(skill.id)
    }

    // Add user message
    const userMessage = createUserMessage(sessionId.value, content)
    messagesStore.addMessage(userMessage)
    emit('message:sent', userMessage)

    // Gather context
    let searchResults: SearchResult[] = []
    let ragResults: RAGResult[] = []

    // Web search (if enabled and not skipped)
    const shouldSearch =
      enableWebSearch &&
      !skipWebSearch &&
      (forceWebSearch || (skill?.webSearchEnabled ?? false))

    if (shouldSearch) {
      searchResults = await performWebSearch(content)
    }

    // RAG search
    const ragBaseIds =
      knowledgeBaseIds.length > 0
        ? knowledgeBaseIds
        : skill?.knowledgeBaseIds || []
    if (enableKnowledge && ragBaseIds.length > 0) {
      ragResults = await performRAGSearch(content, ragBaseIds)
    }

    // Build context
    const contextContent = buildContext(searchResults, ragResults, skill ?? undefined, variables)
    const fullContext = additionalContext
      ? `${contextContent}\n\n${additionalContext}`
      : contextContent

    // Start streaming response
    const streamingMessage = messagesStore.startStreaming(sessionId.value)
    currentMessageId.value = streamingMessage.id
    emit('stream:start', { messageId: streamingMessage.id })

    try {
      if (useDirectAi) {
        // Direct AI service mode
        await sendDirectAi(content, fullContext, streamingMessage.id, skill, mergedSignal, thinking)
      } else {
        // Backend API mode
        await sendViaBackend(content, fullContext, streamingMessage.id, skill, mergedSignal)
      }

      // Finish streaming
      messagesStore.finishStreaming(streamingMessage.id)
      emit('stream:end', {
        messageId: streamingMessage.id,
        usage: tokenUsage.value,
      })
      emit('message:received', messagesStore.getMessage(streamingMessage.id))
    } catch (e) {
      if (e instanceof Error && e.name === 'AbortError') {
        messagesStore.abortStreaming(streamingMessage.id)
        state.value.error = 'Request cancelled'
      } else {
        state.value.error = e instanceof Error ? e.message : 'Unknown error'
        messagesStore.setMessageStatus(streamingMessage.id, 'error')
        emit('error', { error: state.value.error })
      }
    } finally {
      state.value.isStreaming = false
      state.value.isThinking = false
      abortController.value = null
      currentMessageId.value = null
    }
  }

  // Send via direct AI service
  async function sendDirectAi(
    content: string,
    context: string,
    messageId: string,
    skill: Skill | null | undefined,
    signal: AbortSignal,
    thinking?: boolean | ThinkingOptions
  ): Promise<void> {
    const provider = providersStore.currentProvider
    const model = providersStore.currentModel

    if (!provider || !model) {
      throw new Error('No provider or model selected')
    }

    const aiService = getAiService()
    const conversationMessages = messages.value.slice(-10).map((m) => ({
      role: m.role as 'user' | 'assistant' | 'system',
      content: m.content,
    }))

    // Add current message
    conversationMessages.push({ role: 'user', content })

    // Build system message from context
    const systemMessages: Array<{ role: 'system'; content: string }> = []
    if (context) {
      systemMessages.push({ role: 'system', content: context })
    }

    // Normalize thinking options
    const thinkingOptions = thinking
      ? typeof thinking === 'boolean'
        ? { enabled: true, effort: 'medium' as ReasoningEffort }
        : thinking
      : undefined

    await aiService.stream(
      provider,
      model,
      {
        messages: [...systemMessages, ...conversationMessages],
        temperature: skill?.temperature,
        maxTokens: skill?.maxTokens,
        thinking: thinkingOptions,
        signal,
      },
      (chunk: StreamChunk) => handleDirectAiChunk(chunk, messageId)
    )
  }

  // Handle chunks from direct AI
  function handleDirectAiChunk(chunk: StreamChunk, messageId: string): void {
    switch (chunk.type) {
      case 'text':
        // If transitioning from thinking to text, finish the thinking block
        if (state.value.isThinking) {
          state.value.isThinking = false
          messagesStore.finishThinkingBlock(messageId)
          emit('thinking:end', {})
        }
        messagesStore.appendStreamingText(messageId, chunk.content || '')
        emit('stream:chunk', { content: chunk.content })
        break

      case 'thinking':
        if (!state.value.isThinking) {
          state.value.isThinking = true
          messagesStore.startThinkingBlock(messageId)
          emit('thinking:start', {})
        }
        messagesStore.appendThinkingText(messageId, chunk.content || '')
        break

      case 'tool_call':
        if (enableTools && chunk.toolCall) {
          const rawArgs = chunk.toolCall.arguments
          const parsedArgs = typeof rawArgs === 'string'
            ? JSON.parse(rawArgs || '{}')
            : rawArgs || {}
          const toolCall: ToolCall = {
            id: chunk.toolCall.id || crypto.randomUUID(),
            name: chunk.toolCall.name || 'unknown',
            type: 'builtin',
            arguments: parsedArgs,
            status: 'pending',
            createdAt: Date.now(),
          }
          pendingToolCalls.value.push(toolCall)
          emit('tool:call', toolCall)
        }
        break

      case 'usage':
        if (chunk.usage) {
          tokenUsage.value = chunk.usage
        }
        break

      case 'done':
        if (state.value.isThinking) {
          state.value.isThinking = false
          messagesStore.finishThinkingBlock(messageId)
          emit('thinking:end', {})
        }
        break

      case 'error':
        throw new Error(chunk.error || 'Stream error')
    }
  }

  // Send via backend API
  async function sendViaBackend(
    content: string,
    context: string,
    messageId: string,
    skill: Skill | null | undefined,
    signal: AbortSignal
  ): Promise<void> {
    const activeModel = providersStore.activeModel
    const provider = providersStore.currentProvider

    const response = await fetch(`${apiEndpoint}/${sessionId.value}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: content,
        context,
        provider_id: activeModel?.providerId || null,
        model_id: activeModel?.modelId || null,
        provider_type: provider?.type || null,
        api_host: provider?.apiHost || null,
        api_key: provider?.apiKey || null,
        skill_id: skill?.id || null,
        temperature: skill?.temperature,
        max_tokens: skill?.maxTokens,
      }),
      signal,
    })

    if (!response.ok) {
      throw new Error(`Request failed: ${response.status}`)
    }

    const reader = response.body?.getReader()
    if (!reader) {
      throw new Error('Response body is not readable')
    }

    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      if (state.value.isPaused) {
        await new Promise((resolve) => {
          const checkPause = setInterval(() => {
            if (!state.value.isPaused) {
              clearInterval(checkPause)
              resolve(undefined)
            }
          }, 100)
        })
      }

      buffer += decoder.decode(value, { stream: true })

      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = line.slice(6).trim()
          if (!data) continue

          try {
            const event = JSON.parse(data)
            await handleStreamEvent(event, messageId)
          } catch (e) {
            if (e instanceof SyntaxError) continue
            throw e
          }
        }
      }
    }
  }

  // Handle stream events
  async function handleStreamEvent(
    event: Record<string, unknown>,
    messageId: string
  ): Promise<void> {
    switch (event.type) {
      case 'chunk':
        messagesStore.appendStreamingText(messageId, (event.content as string) || '')
        emit('stream:chunk', { content: event.content })
        break

      case 'thinking_start':
        state.value.isThinking = true
        messagesStore.startThinkingBlock(messageId)
        emit('thinking:start', {})
        break

      case 'thinking':
        messagesStore.appendThinkingText(messageId, (event.content as string) || '')
        break

      case 'thinking_end':
        state.value.isThinking = false
        messagesStore.finishThinkingBlock(messageId)
        emit('thinking:end', {})
        break

      case 'tool_call':
        if (enableTools && event.tool_call) {
          const toolCall = event.tool_call as ToolCall
          pendingToolCalls.value.push(toolCall)
          emit('tool:call', toolCall)

          // Execute tool if auto-approve
          const result = await toolsStore.executeToolCall(toolCall)
          emit('tool:result', { toolCall, result })
        }
        break

      case 'usage':
        tokenUsage.value = event.usage as TokenUsage
        break

      // ==================== New SSE Event Types ====================

      case 'artifact_create':
        // New artifact created
        if (event.artifact) {
          const artifact = event.artifact as {
            id: string
            title: string
            type: string
            content: string
            version?: number
          }
          messagesStore.addArtifactBlock(messageId, artifact)
          emit('artifact:create', artifact)
        }
        break

      case 'artifact_update':
        // Artifact content updated
        if (event.artifact) {
          const artifact = event.artifact as {
            id: string
            content: string
            version: number
          }
          messagesStore.updateArtifactBlock(messageId, artifact.id, artifact.content, artifact.version)
          emit('artifact:update', artifact)
        }
        break

      case 'file_generated':
        // File generated by code execution or AI
        if (event.file) {
          const file = event.file as {
            id: string
            filename: string
            mimeType: string
            fileSize: number
            downloadUrl: string
          }
          messagesStore.addFileDownloadBlock(messageId, file)
          emit('file:generated', file)
        }
        break

      case 'code_output':
        // Code execution result
        if (event.execution) {
          const execution = event.execution as {
            id: string
            language: string
            code: string
            stdout?: string
            stderr?: string
            exitCode?: number
            runtimeMs?: number
            outputFiles?: string[]
          }
          messagesStore.addCodeOutputBlock(messageId, execution)
          emit('code:output', execution)
        }
        break

      case 'error':
        throw new Error((event.content as string) || 'Stream error')
    }
  }

  // Control functions
  function pause(): void {
    if (state.value.isStreaming) {
      state.value.isPaused = true
      messagesStore.pauseStreaming()
    }
  }

  function resume(): void {
    if (state.value.isPaused) {
      state.value.isPaused = false
      messagesStore.resumeStreaming()
    }
  }

  function stop(): void {
    if (abortController.value) {
      abortController.value.abort()
      abortController.value = null
    }
  }

  function retry(): void {
    // Prevent race condition: check streaming state to block rapid clicks
    // JavaScript's single-threaded event loop ensures that once send() sets
    // isStreaming = true, subsequent click handlers will see it and return early
    if (state.value.isStreaming) return

    const lastUserMsg = messages.value
      .filter((m) => m.role === 'user')
      .pop()
    if (lastUserMsg) {
      // Delete the failed assistant message
      const lastAssistantMsg = messages.value
        .filter((m) => m.role === 'assistant')
        .pop()
      if (lastAssistantMsg) {
        messagesStore.deleteMessage(lastAssistantMsg.id)
      }
      // Extract content BEFORE deleting (send will recreate the user message)
      const content = lastUserMsg.content
      messagesStore.deleteMessage(lastUserMsg.id)
      // Resend - send() sets isStreaming = true synchronously, blocking further calls
      send(content)
    }
  }

  /**
   * Edit a message and resend from that point
   * This removes the edited message and all subsequent messages,
   * then sends the new content
   */
  function editMessage(messageId: string, newContent: string, sendOpts: SendOptions = {}): void {
    if (!sessionId.value) return

    // Find the message index
    const index = messages.value.findIndex((m) => m.id === messageId)
    if (index === -1) return

    const msg = messages.value[index]
    if (msg.role !== 'user') return // Only edit user messages

    // Delete this message and all subsequent messages
    const messagesToDelete = messages.value.slice(index)
    for (const m of messagesToDelete) {
      messagesStore.deleteMessage(m.id)
    }

    // Send new content
    send(newContent, sendOpts)
  }

  function clearMessages(): void {
    if (sessionId.value) {
      messagesStore.clearSessionMessages(sessionId.value)
    }
  }

  /**
   * Delete a single message by ID
   * If deleting a user message, also deletes all subsequent messages
   */
  function deleteMessage(messageId: string, deleteSubsequent = true): void {
    const index = messages.value.findIndex((m) => m.id === messageId)
    if (index === -1) return

    if (deleteSubsequent) {
      // Delete this message and all subsequent messages
      const messagesToDelete = messages.value.slice(index)
      for (const m of messagesToDelete) {
        messagesStore.deleteMessage(m.id)
      }
    } else {
      // Delete only this message
      messagesStore.deleteMessage(messageId)
    }
  }

  // Skill helpers
  function setSkill(skillId: string | null): void {
    skillsStore.setActiveSkill(skillId)
  }

  function getSkillVariables(): Record<string, string> {
    if (!activeSkill.value) return {}
    return skillsStore.getDefaultVariables(activeSkill.value.id)
  }

  // Export
  function exportChat(format: 'json' | 'markdown' | 'txt' = 'markdown'): void {
    if (!sessionId.value) return
    const result = messagesStore.exportMessages({
      format,
      sessionIds: [sessionId.value],
      includeMetadata: true,
    })
    messagesStore.downloadExport(result)
  }

  // Cleanup
  function cleanup(): void {
    stop()
    listeners.clear()
  }

  return {
    // State
    state,
    currentSession,
    messages,
    activeSkill,
    canSend,
    tokenUsage,
    lastSearchResults,
    lastRAGResults,
    pendingToolCalls,

    // Session
    createSession,
    switchSession,
    loadMessages,

    // Chat
    send,
    pause,
    resume,
    stop,
    retry,
    editMessage,
    deleteMessage,
    clearMessages,

    // Skill
    setSkill,
    getSkillVariables,

    // Search
    performWebSearch,
    performRAGSearch,

    // Export
    exportChat,

    // Events
    on,

    // Cleanup
    cleanup,
  }
}

export type UseChatReturn = ReturnType<typeof useChat>
