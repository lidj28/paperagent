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
}

// ==================== Block Definitions ====================

export interface BaseBlock {
  id: string
  type: MessageBlockType
  status: 'streaming' | 'complete' | 'error'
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
  arguments: Record<string, unknown>
  /** Approval status */
  approval?: 'pending' | 'approved' | 'rejected'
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
