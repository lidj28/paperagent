import api from './client'

// ==================== Types ====================

export interface UploadResponse {
  success: boolean
  session_id: string
  title: string
  filename: string
  page_count: number
  text_length: number
  indexed_chunks: number
  created_at: string
}

export interface SessionInfo {
  id: string
  title: string
  filename: string
  page_count: number
  message_count: number
  last_message_at?: string
  created_at: string
}

export interface SessionDetail {
  id: string
  title: string
  filename: string
  pdf_path: string
  page_count: number
  text_length: number
  indexed_chunks: number
  created_at: string
  updated_at?: string
  last_message_at?: string
}

export interface ChatMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  references: string[]
  timestamp: string
  blocks?: Array<{
    id: string
    type: string
    toolName?: string
    toolId?: string
    arguments?: Record<string, unknown>
    result?: string
    status?: string
  }>
}

export interface SelectionContext {
  text: string
  type?: 'TEXT' | 'BBOX' | 'TABLE_CELL' | 'ELEMENT'
  page?: number
  bbox?: number[]
}

export interface ChatEvent {
  type: 'chunk' | 'citations' | 'intent' | 'done' | 'error' | 'tool_call' | 'tool_result' | 'pending_approval' | 'notice'
  content?: string
  data?: unknown
  message_id?: string
  tool?: string
  args?: Record<string, unknown>
  result?: string
  /** Unique ID for matching tool calls to their results */
  call_id?: string
  /** Request ID for pending approval */
  request_id?: string
}

// ==================== Thread Types ====================

export interface ThreadInfo {
  id: string
  session_id: string
  title?: string
  message_count: number
  created_at: string
  updated_at?: string
}

// ==================== API Functions ====================

/**
 * Upload a PDF file and create a chat session
 */
export async function uploadPdf(file: File, title?: string): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (title) {
    formData.append('title', title)
  }

  const response = await api.post('/pdf-chat/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return response.data
}

/**
 * List all PDF chat sessions
 */
export async function getSessions(limit = 20, offset = 0): Promise<{
  success: boolean
  sessions: SessionInfo[]
  total: number
}> {
  const response = await api.get('/pdf-chat/sessions', {
    params: { limit, offset },
  })
  return response.data
}

/**
 * Get session details
 */
export async function getSession(sessionId: string): Promise<{
  success: boolean
  session: SessionDetail
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}`)
  return response.data
}

/**
 * Get session PDF text content
 */
export async function getSessionText(sessionId: string, maxLength = 50000): Promise<{
  success: boolean
  text: string
  truncated: boolean
  total_length: number
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/text`, {
    params: { max_length: maxLength },
  })
  return response.data
}

/**
 * Delete a session
 */
export async function deleteSession(sessionId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/sessions/${sessionId}`)
  return response.data
}

/**
 * Rename a session
 */
export async function renameSession(sessionId: string, title: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.patch(`/pdf-chat/sessions/${sessionId}`, { title })
  return response.data
}

/**
 * Get message history for a session
 */
export async function getMessages(sessionId: string, limit = 50, offset = 0): Promise<{
  success: boolean
  messages: ChatMessage[]
  total: number
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/messages`, {
    params: { limit, offset },
  })
  return response.data
}

/**
 * Clear all messages in a session
 */
export async function clearMessages(sessionId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/sessions/${sessionId}/messages`)
  return response.data
}

/**
 * Get PDF file URL for viewing
 */
export function getPdfUrl(sessionId: string): string {
  // Construct the URL that Vite will proxy to the backend
  return `/api/pdf-chat/sessions/${sessionId}/pdf`
}

/**
 * Provider configuration for tool calling
 */
export interface ProviderConfig {
  providerType?: string
  apiHost?: string
  apiKey?: string
  modelId?: string
}

/**
 * Stream chat with SSE - returns an async generator
 * @param sessionId - The session ID
 * @param message - The message to send
 * @param selection - Optional selection context
 * @param threadId - Optional thread ID
 * @param signal - Optional AbortSignal for cancellation
 * @param mcpMode - Optional MCP mode: 'off' | 'auto' | 'manual'
 * @param mcpServers - Optional list of MCP server names (for manual mode)
 * @param providerConfig - Optional provider configuration for tool calling
 * @param systemPrompt - Optional system prompt override
 * @param regenerate - Whether this is a regenerate request (skip creating user message)
 */
export async function* streamChat(
  sessionId: string,
  message: string,
  selection?: SelectionContext,
  threadId?: string,
  signal?: AbortSignal,
  mcpMode?: string,
  mcpServers?: string[],
  providerConfig?: ProviderConfig,
  systemPrompt?: string,
  regenerate?: boolean,
): AsyncGenerator<ChatEvent> {
  const response = await fetch(`/api/pdf-chat/sessions/${sessionId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      selection,
      thread_id: threadId,
      mcp_mode: mcpMode,
      mcp_servers: mcpServers,
      // Provider config for tool calling
      provider_type: providerConfig?.providerType,
      api_host: providerConfig?.apiHost,
      api_key: providerConfig?.apiKey,
      model_id: providerConfig?.modelId,
      system_prompt: systemPrompt,
      regenerate: regenerate || false,
    }),
    signal,
  })

  if (!response.ok) {
    throw new Error(`Chat request failed: ${response.status}`)
  }

  const reader = response.body?.getReader()
  if (!reader) {
    throw new Error('Response body is not readable')
  }

  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      // Check if aborted before reading
      if (signal?.aborted) {
        break
      }

      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      // Parse SSE events from buffer
      const lines = buffer.split('\n')
      buffer = lines.pop() || '' // Keep incomplete line in buffer

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = line.slice(6)
          if (data.trim()) {
            try {
              const event = JSON.parse(data) as ChatEvent
              yield event
            } catch {
              // Skip malformed JSON
            }
          }
        }
      }
    }
  } finally {
    reader.releaseLock()
  }
}

// ==================== Thread API Functions ====================

/**
 * List all threads for a session
 */
export async function getThreads(sessionId: string): Promise<{
  success: boolean
  threads: ThreadInfo[]
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/threads`)
  return response.data
}

/**
 * Create a new thread
 */
export async function createThread(sessionId: string, title = '新对话'): Promise<{
  success: boolean
  thread: ThreadInfo
}> {
  const response = await api.post(`/pdf-chat/sessions/${sessionId}/threads`, { title })
  return response.data
}

/**
 * Get a single thread
 */
export async function getThread(threadId: string): Promise<{
  success: boolean
  thread: ThreadInfo
}> {
  const response = await api.get(`/pdf-chat/threads/${threadId}`)
  return response.data
}

/**
 * Rename a thread
 */
export async function renameThread(threadId: string, title: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.patch(`/pdf-chat/threads/${threadId}`, { title })
  return response.data
}

/**
 * Delete a thread
 */
export async function deleteThread(threadId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/threads/${threadId}`)
  return response.data
}

/**
 * Get messages for a thread
 */
export async function getThreadMessages(threadId: string, limit = 50, offset = 0): Promise<{
  success: boolean
  messages: ChatMessage[]
  total: number
}> {
  const response = await api.get(`/pdf-chat/threads/${threadId}/messages`, {
    params: { limit, offset },
  })
  return response.data
}

/**
 * Clear all messages in a thread
 */
export async function clearThreadMessages(threadId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/threads/${threadId}/messages`)
  return response.data
}

/**
 * Delete a single message
 */
export async function deleteMessage(messageId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/messages/${messageId}`)
  return response.data
}

/**
 * Delete messages starting from a specific message (inclusive)
 */
export async function deleteMessagesFrom(threadId: string, messageId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.post(`/pdf-chat/threads/${threadId}/messages/delete-from`, {
    message_id: messageId,
  })
  return response.data
}

/**
 * Update message blocks (tool call information)
 */
export async function updateMessageBlocks(messageId: string, blocks: unknown[]): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.patch(`/pdf-chat/messages/${messageId}/blocks`, { blocks })
  return response.data
}
