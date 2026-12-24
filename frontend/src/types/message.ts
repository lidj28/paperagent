/**
 * Block-based Message Type Definitions
 * Aligned with Cherry-Studio architecture
 */

// ==================== Message Block Types ====================

export enum MessageBlockType {
  /** Main text content (Markdown) */
  TEXT = 'text',
  /** Code block with syntax highlighting */
  CODE = 'code',
  /** LLM thinking/reasoning process */
  THINKING = 'thinking',
  /** Tool call request */
  TOOL_CALL = 'tool_call',
  /** Tool call result */
  TOOL_RESULT = 'tool_result',
  /** Image content */
  IMAGE = 'image',
  /** File reference */
  FILE = 'file',
  /** Citation/reference */
  CITATION = 'citation',
  /** Error message */
  ERROR = 'error',
  /** Web search result */
  WEB_SEARCH = 'web_search',
  /** Interactive HTML/React artifact */
  ARTIFACT = 'artifact',
  /** Downloadable generated file */
  FILE_DOWNLOAD = 'file_download',
  /** Code execution output */
  CODE_OUTPUT = 'code_output',
}

// ==================== Block Definitions ====================

export interface BaseBlock {
  id: string
  type: MessageBlockType
  status: 'streaming' | 'complete' | 'error' | 'running'
  createdAt: number
}

export interface TextBlock extends BaseBlock {
  type: MessageBlockType.TEXT
  content: string
}

export interface CodeBlock extends BaseBlock {
  type: MessageBlockType.CODE
  content: string
  language?: string
  filename?: string
}

export interface ThinkingBlock extends BaseBlock {
  type: MessageBlockType.THINKING
  content: string
  /** Duration in ms */
  duration?: number
  /** Is collapsed in UI */
  collapsed?: boolean
}

export interface ToolCallBlock extends BaseBlock {
  type: MessageBlockType.TOOL_CALL
  toolName: string
  toolId: string
  /** Unique call ID for matching to tool results (required for Cherry alignment) */
  toolCallId: string
  arguments: Record<string, unknown>
  /** Approval status */
  approval?: 'pending' | 'approved' | 'rejected'
  /** Tool execution result */
  result?: string | Record<string, unknown>
}

export interface ToolResultBlock extends BaseBlock {
  type: MessageBlockType.TOOL_RESULT
  toolCallId: string
  toolName: string
  content: string | Record<string, unknown>
  isError?: boolean
}

export interface ImageBlock extends BaseBlock {
  type: MessageBlockType.IMAGE
  url: string
  alt?: string
  width?: number
  height?: number
}

export interface FileBlock extends BaseBlock {
  type: MessageBlockType.FILE
  filename: string
  path: string
  mimeType?: string
  size?: number
}

export interface CitationBlock extends BaseBlock {
  type: MessageBlockType.CITATION
  citations: Citation[]
}

export interface ErrorBlock extends BaseBlock {
  type: MessageBlockType.ERROR
  content: string
  code?: string
  retryable?: boolean
}

export interface WebSearchBlock extends BaseBlock {
  type: MessageBlockType.WEB_SEARCH
  query: string
  results: WebSearchResult[]
}

export interface ArtifactBlock extends BaseBlock {
  type: MessageBlockType.ARTIFACT
  artifactId: string
  title: string
  artifactType: 'html' | 'react' | 'svg' | 'mermaid' | 'chart' | 'canvas'
  content: string
  version?: number
}

export interface FileDownloadBlock extends BaseBlock {
  type: MessageBlockType.FILE_DOWNLOAD
  fileId: string
  filename: string
  mimeType: string
  fileSize: number
  downloadUrl: string
}

export interface CodeOutputBlock extends BaseBlock {
  type: MessageBlockType.CODE_OUTPUT
  executionId: string
  language: string
  code: string
  stdout?: string
  stderr?: string
  exitCode?: number
  runtimeMs?: number
  outputFiles?: string[]
}

// ==================== Union Type ====================

export type MessageBlock =
  | TextBlock
  | CodeBlock
  | ThinkingBlock
  | ToolCallBlock
  | ToolResultBlock
  | ImageBlock
  | FileBlock
  | CitationBlock
  | ErrorBlock
  | WebSearchBlock
  | ArtifactBlock
  | FileDownloadBlock
  | CodeOutputBlock

// ==================== Citation Types ====================

export interface Citation {
  id: string
  /** Citation number displayed in text */
  number: number
  title: string
  url?: string
  snippet?: string
  source: 'web_search' | 'knowledge_base' | 'document'
  favicon?: string
}

export interface WebSearchResult {
  title: string
  url: string
  snippet: string
  favicon?: string
  publishedDate?: string
}

// ==================== Message Definition ====================

export type MessageRole = 'user' | 'assistant' | 'system'

export type MessageStatus =
  | 'pending'    // Waiting to send
  | 'sending'    // Being sent to API
  | 'streaming'  // Receiving streaming response
  | 'searching'  // Web search in progress
  | 'thinking'   // LLM reasoning
  | 'complete'   // Fully received
  | 'error'      // Failed
  | 'paused'     // Stream paused

export interface Message {
  id: string
  /** Session/topic ID */
  sessionId: string
  /** Message role */
  role: MessageRole
  /** Content blocks */
  blocks: MessageBlock[]
  /** Message status */
  status: MessageStatus
  /** Model used for this response */
  model?: {
    id: string
    name: string
    providerId: string
  }
  /** Token usage */
  usage?: TokenUsage
  /** References (legacy, for backward compat) */
  references?: string[]
  /** Raw text content (computed from blocks) */
  content: string
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt?: string
  /** Quoted selections from PDF */
  selections?: Array<{
    text: string
    type?: 'text' | 'bbox' | 'table_cell' | 'element'
    page?: number
    bbox?: number[]
    highlightRects?: Array<{ left: number; top: number; width: number; height: number }>
    captureScale?: number
    regionImageBase64?: string
    elementType?: string
  }>
}

export interface TokenUsage {
  promptTokens: number
  completionTokens: number
  totalTokens: number
  /** Reasoning tokens (for o1 models) */
  reasoningTokens?: number
}

// ==================== Session Types ====================

export interface ChatSession {
  id: string
  title: string
  /** Associated document filename */
  filename?: string
  /** Page count (for PDF sessions) */
  pageCount?: number
  /** Session type */
  type: 'pdf_chat' | 'general_chat'
  /** Message count */
  messageCount: number
  /** Last activity */
  lastMessageAt?: string
  /** Created timestamp */
  createdAt: string
  /** Active skill/assistant */
  skillId?: string
  /** Active knowledge bases */
  knowledgeBaseIds?: string[]
  /** Active tools */
  toolIds?: string[]
  /** Pinned session */
  pinned?: boolean
  /** Session color/tag */
  color?: string
  /** Summary for display */
  summary?: string
  /** Session tags for categorization */
  tags?: string[]
  /** Archived status */
  archived?: boolean
  /** Archive timestamp */
  archivedAt?: string
}

// ==================== Streaming Block Management ====================

/**
 * Active streaming block state
 */
export interface StreamingBlockState {
  /** Message ID being streamed */
  messageId: string
  /** Current active block ID */
  activeBlockId: string
  /** Block type being streamed */
  blockType: MessageBlockType
  /** Start timestamp */
  startedAt: number
  /** Bytes received */
  bytesReceived: number
  /** Is currently paused */
  paused: boolean
}

/**
 * Block operation for streaming updates
 */
export type BlockOperation =
  | { type: 'create'; block: MessageBlock }
  | { type: 'append'; blockId: string; content: string }
  | { type: 'update'; blockId: string; updates: Partial<MessageBlock> }
  | { type: 'complete'; blockId: string }
  | { type: 'error'; blockId: string; error: string }

// ==================== Search Types ====================

export interface MessageSearchQuery {
  /** Text to search for */
  text: string
  /** Filter by session ID */
  sessionId?: string
  /** Filter by role */
  role?: MessageRole
  /** Filter by date range */
  dateFrom?: string
  dateTo?: string
  /** Filter by status */
  status?: MessageStatus
  /** Include block content in search */
  includeBlocks?: boolean
  /** Max results */
  limit?: number
}

export interface MessageSearchResult {
  message: Message
  /** Session info for global search */
  session?: ChatSession
  /** Matched content snippets */
  snippets: string[]
  /** Match score */
  score: number
  /** Highlight positions */
  highlights: Array<{ start: number; end: number }>
}

/** Global search query across all sessions */
export interface GlobalSearchQuery {
  /** Text to search for */
  text: string
  /** Filter by session tags */
  tags?: string[]
  /** Filter by session type */
  sessionType?: 'pdf_chat' | 'general_chat'
  /** Include archived sessions */
  includeArchived?: boolean
  /** Filter by date range */
  dateFrom?: string
  dateTo?: string
  /** Max results */
  limit?: number
}

/** Session search result for history view */
export interface SessionSearchResult {
  session: ChatSession
  /** Matched messages count */
  matchCount: number
  /** Preview snippets from matched messages */
  previews: string[]
  /** Match score */
  score: number
}

// ==================== Export Types ====================

export type ExportFormat = 'json' | 'markdown' | 'html' | 'txt'

export interface ExportOptions {
  format: ExportFormat
  /** Include metadata (timestamps, model info) */
  includeMetadata?: boolean
  /** Include thinking blocks */
  includeThinking?: boolean
  /** Include tool calls */
  includeToolCalls?: boolean
  /** Include raw blocks or just text */
  includeBlocks?: boolean
  /** Sessions to export (empty = all) */
  sessionIds?: string[]
  /** Date range filter */
  dateFrom?: string
  dateTo?: string
}

export interface ExportResult {
  content: string
  filename: string
  mimeType: string
  messageCount: number
  sessionCount: number
}

// ==================== Helper Functions ====================

/**
 * Extract plain text content from message blocks
 */
export function getMessageText(message: Message): string {
  return message.blocks
    .filter((b): b is TextBlock => b.type === MessageBlockType.TEXT)
    .map((b) => b.content)
    .join('\n')
}

/**
 * Create a new text block
 */
export function createTextBlock(content: string, status: BaseBlock['status'] = 'complete'): TextBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.TEXT,
    content,
    status,
    createdAt: Date.now(),
  }
}

/**
 * Create a new thinking block
 */
export function createThinkingBlock(content: string): ThinkingBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.THINKING,
    content,
    status: 'streaming',
    collapsed: false,
    createdAt: Date.now(),
  }
}

/**
 * Create an error block
 */
export function createErrorBlock(content: string, retryable = false): ErrorBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.ERROR,
    content,
    retryable,
    status: 'complete',
    createdAt: Date.now(),
  }
}

/**
 * Create a user message with plain text
 */
export function createUserMessage(sessionId: string, content: string): Message {
  return {
    id: crypto.randomUUID(),
    sessionId,
    role: 'user',
    blocks: [createTextBlock(content)],
    status: 'complete',
    content,
    createdAt: new Date().toISOString(),
  }
}

/**
 * Create an empty assistant message for streaming
 */
export function createAssistantMessage(sessionId: string): Message {
  return {
    id: crypto.randomUUID(),
    sessionId,
    role: 'assistant',
    blocks: [],
    status: 'pending',
    content: '',
    createdAt: new Date().toISOString(),
  }
}

/**
 * Create a code block
 */
export function createCodeBlock(
  content: string,
  language?: string,
  filename?: string
): CodeBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.CODE,
    content,
    language,
    filename,
    status: 'complete',
    createdAt: Date.now(),
  }
}

/**
 * Create a tool call block
 */
export function createToolCallBlock(
  toolName: string,
  toolId: string,
  args: Record<string, unknown>,
  toolCallId?: string
): ToolCallBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.TOOL_CALL,
    toolName,
    toolId,
    toolCallId: toolCallId || `call_${crypto.randomUUID().replace(/-/g, '').slice(0, 16)}`,
    arguments: args,
    approval: 'pending',
    status: 'streaming',
    createdAt: Date.now(),
  }
}

/**
 * Create a tool result block
 */
export function createToolResultBlock(
  toolCallId: string,
  toolName: string,
  content: string | Record<string, unknown>,
  isError = false
): ToolResultBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.TOOL_RESULT,
    toolCallId,
    toolName,
    content,
    isError,
    status: 'complete',
    createdAt: Date.now(),
  }
}

/**
 * Create a web search block
 */
export function createWebSearchBlock(query: string): WebSearchBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.WEB_SEARCH,
    query,
    results: [],
    status: 'streaming',
    createdAt: Date.now(),
  }
}

/**
 * Create an image block
 */
export function createImageBlock(url: string, alt?: string): ImageBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.IMAGE,
    url,
    alt,
    status: 'complete',
    createdAt: Date.now(),
  }
}

/**
 * Create an artifact block
 */
export function createArtifactBlock(
  artifactId: string,
  title: string,
  content: string,
  artifactType: ArtifactBlock['artifactType'] = 'html',
): ArtifactBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.ARTIFACT,
    artifactId,
    title,
    artifactType,
    content,
    status: 'complete',
    createdAt: Date.now(),
  }
}

/**
 * Create a file download block
 */
export function createFileDownloadBlock(
  fileId: string,
  filename: string,
  mimeType: string,
  fileSize: number,
  downloadUrl: string,
): FileDownloadBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.FILE_DOWNLOAD,
    fileId,
    filename,
    mimeType,
    fileSize,
    downloadUrl,
    status: 'complete',
    createdAt: Date.now(),
  }
}

/**
 * Create a code output block
 */
export function createCodeOutputBlock(
  executionId: string,
  language: string,
  code: string,
): CodeOutputBlock {
  return {
    id: crypto.randomUUID(),
    type: MessageBlockType.CODE_OUTPUT,
    executionId,
    language,
    code,
    status: 'streaming',
    createdAt: Date.now(),
  }
}

/**
 * Format message for export
 */
export function formatMessageForExport(message: Message, format: ExportFormat): string {
  const timestamp = new Date(message.createdAt).toLocaleString()
  const role = message.role.charAt(0).toUpperCase() + message.role.slice(1)
  const text = getMessageText(message)

  switch (format) {
    case 'markdown':
      return `### ${role} (${timestamp})\n\n${text}\n\n---\n`
    case 'html':
      return `<div class="message ${message.role}">
  <div class="header">${role} - ${timestamp}</div>
  <div class="content">${text.replace(/\n/g, '<br>')}</div>
</div>\n`
    case 'txt':
      return `[${timestamp}] ${role}:\n${text}\n\n`
    case 'json':
    default:
      return JSON.stringify(message)
  }
}

/**
 * Export session to specified format
 */
export function exportSession(
  session: ChatSession,
  messages: Message[],
  options: ExportOptions
): string {
  const sortedMessages = messages
    .filter((m) => m.sessionId === session.id)
    .sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime())

  switch (options.format) {
    case 'markdown': {
      let md = `# ${session.title}\n\n`
      if (options.includeMetadata) {
        md += `Created: ${session.createdAt}\n`
        md += `Messages: ${session.messageCount}\n\n`
      }
      md += sortedMessages.map((m) => formatMessageForExport(m, 'markdown')).join('\n')
      return md
    }
    case 'html': {
      let html = `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>${session.title}</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; }
    .message { margin: 16px 0; padding: 12px; border-radius: 8px; }
    .user { background: #e3f2fd; }
    .assistant { background: #f5f5f5; }
    .header { font-size: 12px; color: #666; margin-bottom: 8px; }
    .content { white-space: pre-wrap; }
  </style>
</head>
<body>
  <h1>${session.title}</h1>
`
      html += sortedMessages.map((m) => formatMessageForExport(m, 'html')).join('\n')
      html += '</body>\n</html>'
      return html
    }
    case 'txt': {
      let txt = `${session.title}\n${'='.repeat(session.title.length)}\n\n`
      txt += sortedMessages.map((m) => formatMessageForExport(m, 'txt')).join('')
      return txt
    }
    case 'json':
    default:
      return JSON.stringify({ session, messages: sortedMessages }, null, 2)
  }
}
