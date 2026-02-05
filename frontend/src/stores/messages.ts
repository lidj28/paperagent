/**
 * Enhanced Messages Store
 * Block-based message state with streaming, search, and export
 */
import { defineStore } from 'pinia'
import { ref, computed, shallowRef } from 'vue'
import type {
  Message,
  MessageBlock,
  TextBlock,
  ThinkingBlock,
  ArtifactBlock,
  ChatSession,
  MessageStatus,
  StreamingBlockState,
  BlockOperation,
  MessageSearchQuery,
  MessageSearchResult,
  ExportOptions,
  ExportResult,
} from '@/types/message'
import {
  MessageBlockType,
  createTextBlock,
  createThinkingBlock,
  createAssistantMessage,
  createArtifactBlock,
  createFileDownloadBlock,
  createCodeOutputBlock,
  exportSession,
} from '@/types/message'

const STORAGE_KEY = 'paperagent_messages'
const SESSIONS_KEY = 'paperagent_sessions'

type MessageEvent =
  | 'message:added'
  | 'message:updated'
  | 'message:deleted'
  | 'session:created'
  | 'session:updated'
  | 'session:deleted'
  | 'streaming:started'
  | 'streaming:chunk'
  | 'streaming:ended'
  | 'block:created'
  | 'block:updated'

type MessageEventHandler = (data: unknown) => void

export const useMessagesStore = defineStore('messages', () => {
  // ==================== State ====================
  const messages = ref<Map<string, Message>>(new Map())
  const blocks = ref<Map<string, MessageBlock>>(new Map())
  const sessions = ref<Map<string, ChatSession>>(new Map())
  const activeSessionId = ref<string | null>(null)

  // Streaming state
  const streamingState = shallowRef<StreamingBlockState | null>(null)
  const streamingQueue = ref<BlockOperation[]>([])

  // Event system
  const listeners = new Map<MessageEvent, Set<MessageEventHandler>>()

  function emit(event: MessageEvent, data?: unknown): void {
    listeners.get(event)?.forEach((fn) => fn(data))
  }

  function on(event: MessageEvent, handler: MessageEventHandler): () => void {
    if (!listeners.has(event)) listeners.set(event, new Set())
    listeners.get(event)!.add(handler)
    return () => listeners.get(event)?.delete(handler)
  }

  // ==================== Getters ====================

  const activeSession = computed(() => {
    if (!activeSessionId.value) return null
    return sessions.value.get(activeSessionId.value) || null
  })

  const sessionMessages = computed(() => {
    if (!activeSessionId.value) return []
    return Array.from(messages.value.values())
      .filter((m) => m.sessionId === activeSessionId.value)
      .sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime())
  })

  const allSessions = computed(() =>
    Array.from(sessions.value.values()).sort((a, b) => {
      // Pinned sessions first
      if (a.pinned && !b.pinned) return -1
      if (!a.pinned && b.pinned) return 1
      // Then by date
      return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()
    })
  )

  const isStreaming = computed(() => streamingState.value !== null)

  const currentStreamingMessage = computed(() => {
    if (!streamingState.value) return null
    return messages.value.get(streamingState.value.messageId) || null
  })

  // ==================== Block Operations ====================

  function getBlock(blockId: string): MessageBlock | undefined {
    return blocks.value.get(blockId)
  }

  function upsertBlock(block: MessageBlock): void {
    blocks.value.set(block.id, block)
    emit('block:created', block)
  }

  function updateBlockContent(blockId: string, content: string): void {
    const block = blocks.value.get(blockId)
    if (block && 'content' in block) {
      (block as TextBlock).content = content
      emit('block:updated', { blockId, content })
    }
  }

  function appendToBlock(blockId: string, content: string): void {
    const block = blocks.value.get(blockId)
    if (block && 'content' in block) {
      (block as TextBlock).content += content
      if (streamingState.value) {
        streamingState.value.bytesReceived += content.length
      }
      emit('streaming:chunk', { blockId, content, total: (block as TextBlock).content.length })
    }
  }

  function setBlockStatus(blockId: string, status: MessageBlock['status']): void {
    const block = blocks.value.get(blockId)
    if (block) {
      block.status = status
      emit('block:updated', { blockId, status })
    }
  }

  function applyBlockOperation(op: BlockOperation): void {
    switch (op.type) {
      case 'create':
        upsertBlock(op.block)
        break
      case 'append':
        appendToBlock(op.blockId, op.content)
        break
      case 'update': {
        const block = blocks.value.get(op.blockId)
        if (block) Object.assign(block, op.updates)
        break
      }
      case 'complete':
        setBlockStatus(op.blockId, 'complete')
        break
      case 'error':
        setBlockStatus(op.blockId, 'error')
        break
    }
  }

  // ==================== Message Operations ====================

  function getMessage(messageId: string): Message | undefined {
    return messages.value.get(messageId)
  }

  function getMessagesForSession(sessionId: string): Message[] {
    return Array.from(messages.value.values())
      .filter((m) => m.sessionId === sessionId)
      .sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime())
  }

  function addMessage(message: Message): void {
    messages.value.set(message.id, message)
    // Add blocks
    for (const block of message.blocks) {
      blocks.value.set(block.id, block)
    }
    // Update session
    const session = sessions.value.get(message.sessionId)
    if (session) {
      session.messageCount++
      session.lastMessageAt = message.createdAt
    }
    persist()
    emit('message:added', message)
  }

  function updateMessage(messageId: string, updates: Partial<Message>): void {
    const message = messages.value.get(messageId)
    if (message) {
      Object.assign(message, updates, { updatedAt: new Date().toISOString() })
      persist()
      emit('message:updated', message)
    }
  }

  function setMessageStatus(messageId: string, status: MessageStatus): void {
    const message = messages.value.get(messageId)
    if (message) {
      message.status = status
    }
  }

  function addBlockToMessage(messageId: string, block: MessageBlock): void {
    const message = messages.value.get(messageId)
    if (message) {
      blocks.value.set(block.id, block)
      message.blocks.push(block)
      emit('block:created', { messageId, block })
    }
  }

  function deleteMessage(messageId: string): void {
    const message = messages.value.get(messageId)
    if (message) {
      // Remove blocks
      for (const block of message.blocks) {
        blocks.value.delete(block.id)
      }
      messages.value.delete(messageId)
      // Update session
      const session = sessions.value.get(message.sessionId)
      if (session) {
        session.messageCount = Math.max(0, session.messageCount - 1)
      }
      persist()
      emit('message:deleted', { id: messageId })
    }
  }

  /**
   * Replace a message's ID (for regenerate scenarios where backend creates a new message)
   */
  function replaceMessageId(oldId: string, newId: string): void {
    const message = messages.value.get(oldId)
    if (message && oldId !== newId) {
      // Update message ID
      message.id = newId
      // Move to new key in map
      messages.value.delete(oldId)
      messages.value.set(newId, message)
      persist()
    }
  }

  function clearSessionMessages(sessionId: string): void {
    const toDelete: string[] = []
    for (const [id, msg] of messages.value) {
      if (msg.sessionId === sessionId) {
        toDelete.push(id)
        for (const block of msg.blocks) {
          blocks.value.delete(block.id)
        }
      }
    }
    for (const id of toDelete) {
      messages.value.delete(id)
    }
    const session = sessions.value.get(sessionId)
    if (session) {
      session.messageCount = 0
    }
    persist()
  }

  // ==================== Session Operations ====================

  function createSession(
    session: Omit<ChatSession, 'id' | 'createdAt' | 'messageCount'>
  ): ChatSession {
    const newSession: ChatSession = {
      id: crypto.randomUUID(),
      createdAt: new Date().toISOString(),
      messageCount: 0,
      ...session,
    }
    sessions.value.set(newSession.id, newSession)
    persist()
    emit('session:created', newSession)
    return newSession
  }

  function updateSession(sessionId: string, updates: Partial<ChatSession>): void {
    const session = sessions.value.get(sessionId)
    if (session) {
      Object.assign(session, updates)
      persist()
      emit('session:updated', session)
    }
  }

  function deleteSession(sessionId: string): void {
    clearSessionMessages(sessionId)
    sessions.value.delete(sessionId)
    if (activeSessionId.value === sessionId) {
      activeSessionId.value = null
    }
    persist()
    emit('session:deleted', { id: sessionId })
  }

  function setActiveSession(sessionId: string | null): void {
    activeSessionId.value = sessionId
  }

  function pinSession(sessionId: string, pinned: boolean): void {
    updateSession(sessionId, { pinned })
  }

  function getSession(sessionId: string): ChatSession | undefined {
    return sessions.value.get(sessionId)
  }

  // ==================== Enhanced Streaming ====================

  function startStreaming(sessionId: string): Message {
    const message = createAssistantMessage(sessionId)
    message.status = 'streaming'
    addMessage(message)

    streamingState.value = {
      messageId: message.id,
      activeBlockId: '',
      blockType: MessageBlockType.TEXT,
      startedAt: Date.now(),
      bytesReceived: 0,
      paused: false,
    }

    emit('streaming:started', { messageId: message.id })
    return message
  }

  function appendStreamingText(messageId: string, text: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    // Find or create text block
    let textBlock = message.blocks.find(
      (b) => b.type === MessageBlockType.TEXT && b.status === 'streaming'
    ) as TextBlock | undefined

    if (!textBlock) {
      textBlock = createTextBlock('', 'streaming')
      addBlockToMessage(messageId, textBlock)
      if (streamingState.value) {
        streamingState.value.activeBlockId = textBlock.id
        streamingState.value.blockType = MessageBlockType.TEXT
      }
    }

    appendToBlock(textBlock.id, text)
    message.content += text
  }

  function startThinkingBlock(messageId: string): ThinkingBlock | null {
    const message = messages.value.get(messageId)
    if (!message) return null

    const thinkingBlock = createThinkingBlock('')
    addBlockToMessage(messageId, thinkingBlock)

    if (streamingState.value) {
      streamingState.value.activeBlockId = thinkingBlock.id
      streamingState.value.blockType = MessageBlockType.THINKING
    }

    return thinkingBlock
  }

  function appendThinkingText(messageId: string, text: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const thinkingBlock = message.blocks.find(
      (b) => b.type === MessageBlockType.THINKING && b.status === 'streaming'
    ) as ThinkingBlock | undefined

    if (thinkingBlock) {
      appendToBlock(thinkingBlock.id, text)
    }
  }

  function finishThinkingBlock(messageId: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const thinkingBlock = message.blocks.find(
      (b) => b.type === MessageBlockType.THINKING && b.status === 'streaming'
    ) as ThinkingBlock | undefined

    if (thinkingBlock) {
      thinkingBlock.status = 'complete'
      thinkingBlock.duration = Date.now() - thinkingBlock.createdAt
    }
  }

  function pauseStreaming(): void {
    if (streamingState.value) {
      streamingState.value.paused = true
    }
  }

  function resumeStreaming(): void {
    if (streamingState.value) {
      streamingState.value.paused = false
    }
  }

  function finishStreaming(messageId: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    message.status = 'complete'
    for (const block of message.blocks) {
      if (block.status === 'streaming') {
        block.status = 'complete'
      }
    }

    const duration = streamingState.value
      ? Date.now() - streamingState.value.startedAt
      : 0

    streamingState.value = null
    streamingQueue.value = []
    persist()

    emit('streaming:ended', { messageId, duration })
  }

  function abortStreaming(messageId: string): void {
    const message = messages.value.get(messageId)
    if (message) {
      message.status = 'complete'
      for (const block of message.blocks) {
        if (block.status === 'streaming') {
          block.status = 'complete'
        }
      }
    }
    streamingState.value = null
    streamingQueue.value = []
    persist()
  }

  // ==================== New Block Types ====================

  function addArtifactBlock(
    messageId: string,
    artifact: { id: string; title: string; type: string; content: string; version?: number }
  ): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const block = createArtifactBlock(
      artifact.id,
      artifact.title,
      artifact.content,
      artifact.type as ArtifactBlock['artifactType']
    )
    if (artifact.version) block.version = artifact.version
    message.blocks.push(block)
  }

  function updateArtifactBlock(
    messageId: string,
    artifactId: string,
    content: string,
    version: number
  ): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const block = message.blocks.find(
      (b) => b.type === MessageBlockType.ARTIFACT && (b as ArtifactBlock).artifactId === artifactId
    ) as ArtifactBlock | undefined

    if (block) {
      block.content = content
      block.version = version
    }
  }

  function addFileDownloadBlock(
    messageId: string,
    file: { id: string; filename: string; mimeType: string; fileSize: number; downloadUrl: string }
  ): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const block = createFileDownloadBlock(
      file.id,
      file.filename,
      file.mimeType,
      file.fileSize,
      file.downloadUrl
    )
    message.blocks.push(block)
  }

  function addCodeOutputBlock(
    messageId: string,
    execution: {
      id: string
      language: string
      code: string
      stdout?: string
      stderr?: string
      exitCode?: number
      runtimeMs?: number
      outputFiles?: string[]
    }
  ): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const block = createCodeOutputBlock(execution.id, execution.language, execution.code)
    block.stdout = execution.stdout
    block.stderr = execution.stderr
    block.exitCode = execution.exitCode
    block.runtimeMs = execution.runtimeMs
    block.outputFiles = execution.outputFiles
    block.status = 'complete'
    message.blocks.push(block)
  }

  // ==================== Search ====================

  function searchMessages(query: MessageSearchQuery): MessageSearchResult[] {
    const results: MessageSearchResult[] = []
    const searchText = query.text.toLowerCase()

    for (const message of messages.value.values()) {
      // Apply filters
      if (query.sessionId && message.sessionId !== query.sessionId) continue
      if (query.role && message.role !== query.role) continue
      if (query.status && message.status !== query.status) continue
      if (query.dateFrom && message.createdAt < query.dateFrom) continue
      if (query.dateTo && message.createdAt > query.dateTo) continue

      // Search in content
      const content = message.content.toLowerCase()
      const index = content.indexOf(searchText)

      if (index !== -1) {
        // Extract snippet
        const start = Math.max(0, index - 50)
        const end = Math.min(content.length, index + searchText.length + 50)
        const snippet = message.content.substring(start, end)

        results.push({
          message,
          snippets: [snippet],
          score: 1 - index / content.length, // Simple scoring
          highlights: [{ start: index, end: index + searchText.length }],
        })
      }

      // Search in blocks if requested
      if (query.includeBlocks) {
        for (const block of message.blocks) {
          if ('content' in block) {
            const blockContent = (block as TextBlock).content.toLowerCase()
            const blockIndex = blockContent.indexOf(searchText)
            if (blockIndex !== -1 && index === -1) {
              results.push({
                message,
                snippets: [(block as TextBlock).content.substring(
                  Math.max(0, blockIndex - 50),
                  Math.min(blockContent.length, blockIndex + searchText.length + 50)
                )],
                score: 0.8,
                highlights: [{ start: blockIndex, end: blockIndex + searchText.length }],
              })
            }
          }
        }
      }
    }

    // Sort by score and apply limit
    results.sort((a, b) => b.score - a.score)
    return query.limit ? results.slice(0, query.limit) : results
  }

  // ==================== Global Search ====================

  /**
   * Search across all sessions with session info
   */
  function globalSearch(query: {
    text: string
    tags?: string[]
    sessionType?: 'pdf_chat' | 'general_chat'
    includeArchived?: boolean
    dateFrom?: string
    dateTo?: string
    limit?: number
  }): MessageSearchResult[] {
    const results: MessageSearchResult[] = []
    const searchText = query.text.toLowerCase()

    for (const message of messages.value.values()) {
      const session = sessions.value.get(message.sessionId)
      if (!session) continue

      // Filter by session type
      if (query.sessionType && session.type !== query.sessionType) continue

      // Filter archived
      if (!query.includeArchived && session.archived) continue

      // Filter by tags
      if (query.tags?.length && !query.tags.some(t => session.tags?.includes(t))) continue

      // Filter by date
      if (query.dateFrom && message.createdAt < query.dateFrom) continue
      if (query.dateTo && message.createdAt > query.dateTo) continue

      // Search in content
      const content = message.content.toLowerCase()
      const index = content.indexOf(searchText)

      if (index !== -1) {
        const start = Math.max(0, index - 50)
        const end = Math.min(content.length, index + searchText.length + 50)
        const snippet = message.content.substring(start, end)

        results.push({
          message,
          session,
          snippets: [snippet],
          score: 1 - index / content.length,
          highlights: [{ start: index, end: index + searchText.length }],
        })
      }
    }

    results.sort((a, b) => b.score - a.score)
    return query.limit ? results.slice(0, query.limit) : results
  }

  /**
   * Search sessions by title, tags, or content
   */
  function searchSessions(query: {
    text?: string
    tags?: string[]
    type?: 'pdf_chat' | 'general_chat'
    includeArchived?: boolean
    dateFrom?: string
    dateTo?: string
  }): ChatSession[] {
    const searchText = query.text?.toLowerCase() || ''

    return Array.from(sessions.value.values()).filter(session => {
      // Filter archived
      if (!query.includeArchived && session.archived) return false

      // Filter by type
      if (query.type && session.type !== query.type) return false

      // Filter by tags
      if (query.tags?.length && !query.tags.some(t => session.tags?.includes(t))) return false

      // Filter by date
      if (query.dateFrom && session.createdAt < query.dateFrom) return false
      if (query.dateTo && session.createdAt > query.dateTo) return false

      // Search in title
      if (searchText && !session.title.toLowerCase().includes(searchText)) {
        // Also search in summary
        if (!session.summary?.toLowerCase().includes(searchText)) {
          return false
        }
      }

      return true
    }).sort((a, b) => {
      // Pinned first
      if (a.pinned && !b.pinned) return -1
      if (!a.pinned && b.pinned) return 1
      // Then by date
      return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()
    })
  }

  // ==================== Session Tags ====================

  /**
   * Add tags to a session
   */
  function addSessionTags(sessionId: string, tags: string[]): void {
    const session = sessions.value.get(sessionId)
    if (session) {
      const existingTags = session.tags || []
      session.tags = [...new Set([...existingTags, ...tags])]
      persist()
      emit('session:updated', session)
    }
  }

  /**
   * Remove tags from a session
   */
  function removeSessionTags(sessionId: string, tags: string[]): void {
    const session = sessions.value.get(sessionId)
    if (session && session.tags) {
      session.tags = session.tags.filter(t => !tags.includes(t))
      persist()
      emit('session:updated', session)
    }
  }

  /**
   * Get all unique tags across sessions
   */
  function getAllTags(): string[] {
    const tags = new Set<string>()
    for (const session of sessions.value.values()) {
      session.tags?.forEach(t => tags.add(t))
    }
    return Array.from(tags).sort()
  }

  // ==================== Session Archive ====================

  /**
   * Archive a session
   */
  function archiveSession(sessionId: string): void {
    const session = sessions.value.get(sessionId)
    if (session) {
      session.archived = true
      session.archivedAt = new Date().toISOString()
      persist()
      emit('session:updated', session)
    }
  }

  /**
   * Unarchive a session
   */
  function unarchiveSession(sessionId: string): void {
    const session = sessions.value.get(sessionId)
    if (session) {
      session.archived = false
      session.archivedAt = undefined
      persist()
      emit('session:updated', session)
    }
  }

  /**
   * Get archived sessions
   */
  function getArchivedSessions(): ChatSession[] {
    return Array.from(sessions.value.values())
      .filter(s => s.archived)
      .sort((a, b) => {
        const aTime = a.archivedAt ? new Date(a.archivedAt).getTime() : 0
        const bTime = b.archivedAt ? new Date(b.archivedAt).getTime() : 0
        return bTime - aTime
      })
  }

  // ==================== Export ====================

  function exportMessages(options: ExportOptions): ExportResult {
    const targetSessions = options.sessionIds?.length
      ? options.sessionIds.map((id) => sessions.value.get(id)).filter(Boolean) as ChatSession[]
      : Array.from(sessions.value.values())

    // Filter by date if specified
    const filteredSessions = targetSessions.filter((s) => {
      if (options.dateFrom && s.createdAt < options.dateFrom) return false
      if (options.dateTo && s.createdAt > options.dateTo) return false
      return true
    })

    const allMessages = Array.from(messages.value.values())
    let content = ''
    let messageCount = 0

    switch (options.format) {
      case 'markdown':
        content = filteredSessions
          .map((s) => exportSession(s, allMessages, options))
          .join('\n\n')
        break
      case 'html': {
        content = `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Chat Export</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; }
    .session { margin-bottom: 40px; border-bottom: 2px solid #eee; padding-bottom: 20px; }
    .message { margin: 16px 0; padding: 12px; border-radius: 8px; }
    .user { background: #e3f2fd; }
    .assistant { background: #f5f5f5; }
    .header { font-size: 12px; color: #666; margin-bottom: 8px; }
    .content { white-space: pre-wrap; }
  </style>
</head>
<body>
`
        for (const session of filteredSessions) {
          content += `<div class="session"><h1>${session.title}</h1>\n`
          content += exportSession(session, allMessages, { ...options, format: 'html' })
          content += `</div>\n`
          messageCount += session.messageCount
        }
        content += '</body>\n</html>'
        break
      }
      case 'txt':
        content = filteredSessions
          .map((s) => exportSession(s, allMessages, options))
          .join('\n\n')
        break
      case 'json':
      default:
        content = JSON.stringify({
          exportedAt: new Date().toISOString(),
          sessions: filteredSessions.map((s) => ({
            ...s,
            messages: allMessages
              .filter((m) => m.sessionId === s.id)
              .sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime()),
          })),
        }, null, 2)
        break
    }

    const mimeTypes: Record<string, string> = {
      json: 'application/json',
      markdown: 'text/markdown',
      html: 'text/html',
      txt: 'text/plain',
    }

    const extensions: Record<string, string> = {
      json: 'json',
      markdown: 'md',
      html: 'html',
      txt: 'txt',
    }

    return {
      content,
      filename: `chat-export-${new Date().toISOString().slice(0, 10)}.${extensions[options.format]}`,
      mimeType: mimeTypes[options.format],
      messageCount: filteredSessions.reduce((sum, s) => sum + s.messageCount, 0),
      sessionCount: filteredSessions.length,
    }
  }

  function downloadExport(result: ExportResult): void {
    const blob = new Blob([result.content], { type: result.mimeType })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = result.filename
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  // ==================== Persistence ====================

  function persist(): void {
    try {
      const messagesData = Array.from(messages.value.values())
      const sessionsData = Array.from(sessions.value.values())
      localStorage.setItem(STORAGE_KEY, JSON.stringify(messagesData))
      localStorage.setItem(SESSIONS_KEY, JSON.stringify(sessionsData))
    } catch (e) {
      console.error('Failed to persist messages:', e)
    }
  }

  function load(): void {
    try {
      const sessionsData = localStorage.getItem(SESSIONS_KEY)
      const messagesData = localStorage.getItem(STORAGE_KEY)

      if (sessionsData) {
        const parsed: ChatSession[] = JSON.parse(sessionsData)
        sessions.value = new Map(parsed.map((s) => [s.id, s]))
      }

      if (messagesData) {
        const parsed: Message[] = JSON.parse(messagesData)
        messages.value = new Map(parsed.map((m) => [m.id, m]))
        // Rebuild blocks map
        for (const msg of parsed) {
          for (const block of msg.blocks) {
            blocks.value.set(block.id, block)
          }
        }
      }
    } catch (e) {
      console.error('Failed to load messages:', e)
    }
  }

  // Initialize
  load()

  return {
    // State
    messages,
    blocks,
    sessions,
    activeSessionId,
    streamingState,

    // Getters
    activeSession,
    sessionMessages,
    allSessions,
    isStreaming,
    currentStreamingMessage,

    // Block operations
    getBlock,
    upsertBlock,
    updateBlockContent,
    appendToBlock,
    setBlockStatus,
    applyBlockOperation,

    // Message operations
    getMessage,
    getMessagesForSession,
    addMessage,
    updateMessage,
    setMessageStatus,
    addBlockToMessage,
    deleteMessage,
    replaceMessageId,
    clearSessionMessages,

    // Session operations
    createSession,
    updateSession,
    deleteSession,
    setActiveSession,
    pinSession,
    getSession,

    // Enhanced streaming
    startStreaming,
    appendStreamingText,
    startThinkingBlock,
    appendThinkingText,
    finishThinkingBlock,
    pauseStreaming,
    resumeStreaming,
    finishStreaming,
    abortStreaming,

    // New block types
    addArtifactBlock,
    updateArtifactBlock,
    addFileDownloadBlock,
    addCodeOutputBlock,

    // Search
    searchMessages,
    globalSearch,
    searchSessions,

    // Session tags
    addSessionTags,
    removeSessionTags,
    getAllTags,

    // Session archive
    archiveSession,
    unarchiveSession,
    getArchivedSessions,

    // Export
    exportMessages,
    downloadExport,

    // Events
    on,

    // Persistence
    persist,
    load,
  }
})
