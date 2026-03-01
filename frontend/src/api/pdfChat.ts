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
  paper_id?: string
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

export interface HighlightRect {
  left: number
  top: number
  width: number
  height: number
}

export interface SelectionContext {
  text: string
  type?: 'text' | 'bbox' | 'table_cell' | 'element'
  page?: number
  bbox?: number[]
  /** Persistent highlight rects relative to the page element (px at capture scale) */
  highlightRects?: HighlightRect[]
  /** The scale factor when rects were captured, for rescaling on zoom */
  captureScale?: number
  /** Base64 data URL of cropped region image (for figure elements) */
  regionImageBase64?: string
  /** Original element type (e.g. 'table', 'figure') for rendering hints */
  elementType?: string
}

export interface ChatEvent {
  type: 'chunk' | 'citations' | 'kb_citations' | 'intent' | 'done' | 'error' | 'tool_call' | 'tool_result' | 'pending_approval' | 'notice' | 'thinking_start' | 'thinking_delta' | 'thinking_complete'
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
  /** KB citation results */
  kb_citations?: Array<{
    source: string
    page?: number
    snippet: string
    score: number
    item_id: string
    kb_id: string
  }>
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

  // Let Axios auto-detect FormData and set Content-Type with correct boundary
  // (Cherry Studio pattern: never manually set multipart/form-data header)
  const response = await api.post('/pdf-chat/upload', formData)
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
 * @param reasoningEffort - Optional thinking effort: 'off' | 'low' | 'medium' | 'high'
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
  reasoningEffort?: string,
  skillId?: string,
  assistantId?: string,
  contextCount?: number,
  enablePdfContext?: boolean,
  attachments?: Array<{ name: string; type: string; mimeType: string; base64?: string; serverPath?: string; size?: number }>,
  selections?: SelectionContext[],
  contextRange?: number,
  knowledgeBaseIds?: string[],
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
      // Thinking/reasoning support
      reasoning_effort: reasoningEffort && reasoningEffort !== 'off' ? reasoningEffort : undefined,
      // Assistant context management
      skill_id: skillId,
      assistant_id: assistantId,
      context_count: contextCount,
      // PDF context control
      enable_pdf_context: enablePdfContext ?? true,
      // Attachments
      attachments: attachments?.map(a => ({
        name: a.name,
        type: a.type,
        mime_type: a.mimeType,
        base64: a.base64,
        server_path: a.serverPath,
        size: a.size || 0,
      })),
      // Selections (quoted text contexts for history rendering)
      selections: selections?.map(s => ({
        text: s.text,
        type: s.type,
        page: s.page,
        bbox: s.bbox,
        regionImageBase64: s.regionImageBase64,
        elementType: s.elementType,
      })),
      // Context range around quoted selections
      context_range: contextRange,
      // Knowledge base IDs
      knowledge_base_ids: knowledgeBaseIds,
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

/**
 * Get URL for a cropped region image from a PDF page
 * @param sessionId - Session ID
 * @param page - Page number (1-indexed)
 * @param bbox - Normalized bbox [x0, y0, x1, y1] (0-1)
 * @param dpi - Render DPI (default 200)
 */
export function getRegionImageUrl(
  sessionId: string,
  page: number,
  bbox: number[],
  dpi = 200,
): string {
  return `/api/pdf-chat/sessions/${sessionId}/region-image?page=${page}&bbox=${bbox.join(',')}&dpi=${dpi}`
}

/**
 * Fetch a cropped region image as base64
 */
export async function fetchRegionImageBase64(
  sessionId: string,
  page: number,
  bbox: number[],
  dpi = 200,
): Promise<string> {
  const url = getRegionImageUrl(sessionId, page, bbox, dpi)
  const resp = await fetch(url)
  if (!resp.ok) throw new Error(`Failed to fetch region image: ${resp.status}`)
  const blob = await resp.blob()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onloadend = () => resolve(reader.result as string)
    reader.onerror = reject
    reader.readAsDataURL(blob)
  })
}

// ==================== Paper Analysis (linked paper) ====================

export interface SessionPaperAnalysis {
  has_analysis: boolean
  paper_id: string | null
  title?: string
  score?: number
  recommendation?: string
  is_analyzed?: boolean
  analysis?: Record<string, any>
  topics?: string | string[]
  authors?: string | string[]
  published_date?: string
  source?: string
  has_code?: boolean
  code_url?: string
  citation_count?: number
  url?: string
}

export async function getSessionPaperAnalysis(sessionId: string): Promise<SessionPaperAnalysis> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/paper-analysis`)
  return response.data
}

// ==================== Structure & Parse API ====================

export interface StructuredRegion {
  id: string
  page: number
  type: string
  label: string
  bbox: { x: number; y: number; w: number; h: number }
  content?: string
  html?: string
  latex?: string
  confidence: number
  metadata?: Record<string, unknown>
}

export interface ParseMethod {
  id: string
  name: string
  description: string
  available: boolean
}

/**
 * Get structured elements for a session (cached)
 */
export async function getStructuredElements(
  sessionId: string,
  page?: number,
): Promise<{ regions: StructuredRegion[] }> {
  const params: Record<string, unknown> = {}
  if (page !== undefined) params.page = page
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/structure`, { params })
  return response.data
}

/**
 * Get Markdown text for a session
 */
export async function getSessionMarkdown(sessionId: string): Promise<{
  success: boolean
  markdown: string
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/markdown`)
  return response.data
}

/**
 * Re-parse PDF structure with a specific method
 */
export async function reparseStructure(
  sessionId: string,
  method: string = 'auto',
): Promise<{
  success: boolean
  method?: string
  element_count?: number
  page_count?: number
  error?: string
}> {
  const response = await api.post(`/pdf-chat/sessions/${sessionId}/reparse`, { method })
  return response.data
}

/**
 * Get available parse methods
 */
export async function getParseMethods(): Promise<{ methods: ParseMethod[] }> {
  const response = await api.get('/pdf-chat/parse-methods')
  return response.data
}
