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
  // 文档库分级分类（后端持久化，见 api/documentLibrary.ts）
  folder_id?: string | null
  tags?: string[]
  pinned?: boolean
  archived?: boolean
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
  versions?: Array<{ content: string; blocks?: unknown[]; timestamp?: string }>
  activeVersion?: number
  /** 知识库引用（后端落库，刷新后恢复"参考来源"面板） */
  kbCitations?: Array<{
    source: string
    kb_name?: string
    page?: number | null
    score: number
    snippet: string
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
  /** 同一页上紧邻选区的文本，不包含选区。只用于当前提问。 */
  context?: { before: string; after: string }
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

const QUOTE_RADIUS = 360

/** 正式引用及旧版速答接口的同页范围。 */
export function quoteWindow(context: SelectionContext['context']) {
  return context && {
    before: Array.from(context.before).slice(-QUOTE_RADIUS).join(''),
    after: Array.from(context.after).slice(0, QUOTE_RADIUS).join(''),
  }
}

export interface ChatEvent {
  type: 'chunk' | 'citations' | 'kb_citations' | 'intent' | 'done' | 'error' | 'tool_call' | 'tool_result' | 'pending_approval' | 'notice' | 'thinking_start' | 'thinking_delta' | 'thinking_complete' | 'thread_updated' | 'user_message'
  content?: string
  /** 速答 done 事件，按 Unicode 字符计数，不回传论文文本。 */
  context_used?: { before: number; after: number }
  data?: unknown
  message_id?: string
  tool?: string
  args?: Record<string, unknown>
  result?: string
  /** Unique ID for matching tool calls to their results */
  call_id?: string
  /** Request ID for pending approval */
  request_id?: string
  /** thread_updated 事件：后端自动命名后的对话线程标题 */
  thread_id?: string
  title?: string
  /** done 事件：该消息的版本总数与当前版本下标（重新生成） */
  versions?: number
  active_version?: number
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
 *
 * @param onUploadProgress 网络上传进度回调（0-100）；到 100 后服务端仍需解析/索引，
 *                         响应返回前调用方应展示"解析中"状态
 */
export async function uploadPdf(
  file: File,
  title?: string,
  onUploadProgress?: (percent: number) => void,
): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (title) {
    formData.append('title', title)
  }

  // Let Axios auto-detect FormData and set Content-Type with correct boundary
  // (Cherry Studio pattern: never manually set multipart/form-data header)
  const response = await api.post('/pdf-chat/upload', formData, {
    // 大文件上传 + 服务端解析可远超默认 30s 超时
    timeout: 0,
    // 上传非幂等：超时/网络错误重试会创建重复会话
    _noRetry: true,
    onUploadProgress: (e) => {
      if (onUploadProgress && e.total) {
        onUploadProgress(Math.round((e.loaded / e.total) * 100))
      }
    },
  } as Parameters<typeof api.post>[2])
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
 * @param skillsEnabled - 技能包加载工具开关（省略 = 后端默认全部常驻）
 * @param skillNames - 限定技能目录范围（省略 = 全部）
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
  contextCount?: number,
  enablePdfContext?: boolean,
  attachments?: Array<{ name: string; type: string; mimeType: string; base64?: string; serverPath?: string; size?: number }>,
  selections?: SelectionContext[],
  contextRange?: number,
  knowledgeBaseIds?: string[],
  webSearchEnabled?: boolean,
  regenerateMessageId?: string,
  /** 启用的助手 ID：其人格/模型/记忆/能力由后端应用 */
  assistantId?: string | null,
  /** 技能包（.claude/skills/）范围控制 */
  skillsEnabled?: boolean,
  skillNames?: string[],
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
      regenerate_message_id: regenerateMessageId,
      // Thinking/reasoning support
      reasoning_effort: reasoningEffort,
      // Assistant context management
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
      // Built-in web search tool
      web_search_enabled: webSearchEnabled || false,
      // 助手（人格/模型/记忆/能力）
      assistant_id: assistantId || undefined,
      // 技能包（.claude/skills/）：undefined 时后端默认全部常驻
      skills_enabled: skillsEnabled,
      skill_names: skillNames,
    }),
    signal,
  })

  if (!response.ok) {
    throw new Error(`Chat request failed: ${response.status}`)
  }

  yield* readSseStream<ChatEvent>(response, signal)
}

/** SSE 响应体 → 事件流（streamChat / streamQuickAsk 共用） */
async function* readSseStream<T>(
  response: Response,
  signal?: AbortSignal,
): AsyncGenerator<T> {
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
              yield JSON.parse(data) as T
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

// ==================== 选区速答（伴随窗口） ====================

/** 伴随窗口支持的动作 */
export type QuickAskAction = 'explain' | 'translate' | 'summarize' | 'search' | 'ask'

export interface QuickAskParams {
  action: QuickAskAction
  text: string
  page?: number
  context?: SelectionContext['context']
  /** 追问内容（action='ask'） */
  message?: string
  /** 浮窗内多轮上下文 */
  history?: Array<{ role: string; content: string }>
  providerConfig?: ProviderConfig
  reasoningEffort?: string
  webSearch?: boolean
}

/**
 * 选区速答在阅读器浮窗显示，临时消息不存档。自动方向可在本机保留主题词指纹。
 * 事件与 streamChat 同构（chunk / thinking_* / tool_* / done / error）。
 */
export async function* streamQuickAsk(
  sessionId: string,
  params: QuickAskParams,
  signal?: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const response = await fetch(`/api/pdf-chat/sessions/${sessionId}/quick-ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      action: params.action,
      text: params.text,
      page: params.page,
      context: params.context,
      message: params.message,
      history: params.history,
      provider_type: params.providerConfig?.providerType,
      api_host: params.providerConfig?.apiHost,
      api_key: params.providerConfig?.apiKey,
      model_id: params.providerConfig?.modelId,
      reasoning_effort: params.reasoningEffort && params.reasoningEffort !== 'off'
        ? params.reasoningEffort
        : undefined,
      web_search: params.webSearch || false,
    }),
    signal,
  })

  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail
    // 旧后端会在生成开始前拒绝 360 字以上的候选。只为这类校验错误
    // 缩短上下文并重发一次，避免在网络错误或已开始推理后重复计费。
    if (response.status === 422 && params.context && Array.isArray(detail) && detail.length &&
        detail.every(d => d?.type === 'string_too_long' && d.ctx?.max_length === QUOTE_RADIUS &&
          d.loc?.[1] === 'context' && ['before', 'after'].includes(d.loc[2]))) {
      const context = quoteWindow(params.context)
      if (context && (context.before !== params.context.before || context.after !== params.context.after)) {
        yield* streamQuickAsk(sessionId, { ...params, context }, signal)
        return
      }
    }
    throw new Error(typeof detail === 'string' ? detail : `速答请求失败（${response.status}）`)
  }

  yield* readSseStream<ChatEvent>(response, signal)
}

/** 把伴随窗口的问答转入正式对话（thread_id 为空则新建对话） */
export async function attachQuickAsk(
  sessionId: string,
  payload: {
    question: string
    answer: string
    blocks?: unknown[]
    followups?: Array<{ question: string; answer: string; blocks?: unknown[] }>
    selection?: SelectionContext | null
    threadId?: string | null
    title?: string
  },
): Promise<{
  success: boolean
  thread_id: string
  title?: string
  created: boolean
  user_message_id: string
  assistant_message_id: string
}> {
  const response = await api.post(`/pdf-chat/sessions/${sessionId}/quick-ask/attach`, {
    question: payload.question,
    answer: payload.answer,
    blocks: payload.blocks,
    followups: payload.followups,
    selection: payload.selection ? { ...payload.selection, context: undefined } : undefined,
    thread_id: payload.threadId || undefined,
    title: payload.title,
  })
  return response.data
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
 * 切换某条助手回答展示的版本（重新生成产生的多版本）
 */
export async function setMessageVersion(messageId: string, index: number): Promise<{
  success: boolean
  message: ChatMessage & { versions?: unknown[]; activeVersion?: number }
}> {
  const response = await api.post(`/pdf-chat/messages/${messageId}/version`, { index })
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
