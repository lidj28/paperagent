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
  /** 重新生成产生的回答版本数（>1 时消息下方出现左右切换） */
  versionCount?: number
  /** 当前展示的版本序号（0 起） */
  activeVersion?: number
  /** 知识库引用（"参考来源"面板） */
  kbCitations?: KBCitation[]
}

/** 知识库检索引用 */
export interface KBCitation {
  source: string
  kb_name?: string
  page?: number | null
  score: number
  snippet: string
}

export interface TokenUsage {
  promptTokens: number
  completionTokens: number
  totalTokens: number
  /** Reasoning tokens (for o1 models) */
  reasoningTokens?: number
}

// ==================== Helper Functions ====================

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
