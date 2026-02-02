/**
 * Unified Stream Chunk Types
 *
 * Standardized chunk types for AI streaming responses.
 * Based on Cherry-Studio's ChunkType enum with adaptations for PaperAgent.
 */

// ==================== Chunk Type Enum ====================

export enum ChunkType {
  // Block lifecycle
  BLOCK_CREATED = 'block_created',
  BLOCK_IN_PROGRESS = 'block_in_progress',
  BLOCK_COMPLETE = 'block_complete',

  // LLM Response lifecycle
  LLM_RESPONSE_CREATED = 'llm_response_created',
  LLM_RESPONSE_IN_PROGRESS = 'llm_response_in_progress',
  LLM_RESPONSE_COMPLETE = 'llm_response_complete',

  // Text content
  TEXT_START = 'text.start',
  TEXT_DELTA = 'text.delta',
  TEXT_COMPLETE = 'text.complete',

  // Thinking/Reasoning content
  THINKING_START = 'thinking.start',
  THINKING_DELTA = 'thinking.delta',
  THINKING_COMPLETE = 'thinking.complete',

  // Code content
  CODE_START = 'code.start',
  CODE_DELTA = 'code.delta',
  CODE_COMPLETE = 'code.complete',

  // Image generation
  IMAGE_CREATED = 'image.created',
  IMAGE_DELTA = 'image.delta',
  IMAGE_COMPLETE = 'image.complete',

  // Audio generation
  AUDIO_START = 'audio.start',
  AUDIO_DELTA = 'audio.delta',
  AUDIO_COMPLETE = 'audio.complete',

  // Tool calls
  TOOL_CALL_CREATED = 'tool_call.created',
  TOOL_CALL_DELTA = 'tool_call.delta',
  TOOL_CALL_COMPLETE = 'tool_call.complete',

  // Tool results
  TOOL_RESULT_START = 'tool_result.start',
  TOOL_RESULT_DELTA = 'tool_result.delta',
  TOOL_RESULT_COMPLETE = 'tool_result.complete',

  // MCP Tool calls
  MCP_TOOL_CREATED = 'mcp_tool.created',
  MCP_TOOL_PENDING = 'mcp_tool.pending',
  MCP_TOOL_IN_PROGRESS = 'mcp_tool.in_progress',
  MCP_TOOL_STREAMING = 'mcp_tool.streaming',
  MCP_TOOL_COMPLETE = 'mcp_tool.complete',

  // Web search
  WEB_SEARCH_START = 'web_search.start',
  WEB_SEARCH_IN_PROGRESS = 'web_search.in_progress',
  WEB_SEARCH_COMPLETE = 'web_search.complete',

  // LLM internal web search (e.g., Gemini, GPT with browsing)
  LLM_WEB_SEARCH_IN_PROGRESS = 'llm_web_search.in_progress',
  LLM_WEB_SEARCH_COMPLETE = 'llm_web_search.complete',

  // Knowledge base search
  KNOWLEDGE_SEARCH_START = 'knowledge_search.start',
  KNOWLEDGE_SEARCH_IN_PROGRESS = 'knowledge_search.in_progress',
  KNOWLEDGE_SEARCH_COMPLETE = 'knowledge_search.complete',

  // Citations
  CITATION_CREATED = 'citation.created',
  CITATION_DELTA = 'citation.delta',
  CITATION_COMPLETE = 'citation.complete',

  // File operations
  FILE_CREATED = 'file.created',
  FILE_COMPLETE = 'file.complete',

  // Artifact operations
  ARTIFACT_CREATED = 'artifact.created',
  ARTIFACT_DELTA = 'artifact.delta',
  ARTIFACT_COMPLETE = 'artifact.complete',

  // Progress indicators
  PROGRESS_UPDATE = 'progress.update',

  // Usage/metrics
  USAGE_UPDATE = 'usage.update',

  // Error
  ERROR = 'error',

  // Done signal
  DONE = 'done',

  // Raw passthrough
  RAW = 'raw',
}

// ==================== Base Chunk Interface ====================

export interface BaseChunk {
  type: ChunkType
  timestamp?: number
  chunkId?: string
}

// ==================== Text Chunks ====================

export interface TextStartChunk extends BaseChunk {
  type: ChunkType.TEXT_START
}

export interface TextDeltaChunk extends BaseChunk {
  type: ChunkType.TEXT_DELTA
  text: string
}

export interface TextCompleteChunk extends BaseChunk {
  type: ChunkType.TEXT_COMPLETE
  text: string
}

// ==================== Thinking Chunks ====================

export interface ThinkingStartChunk extends BaseChunk {
  type: ChunkType.THINKING_START
}

export interface ThinkingDeltaChunk extends BaseChunk {
  type: ChunkType.THINKING_DELTA
  text: string
  thinkingMs?: number
}

export interface ThinkingCompleteChunk extends BaseChunk {
  type: ChunkType.THINKING_COMPLETE
  text: string
  thinkingMs?: number
}

// ==================== Code Chunks ====================

export interface CodeStartChunk extends BaseChunk {
  type: ChunkType.CODE_START
  language?: string
}

export interface CodeDeltaChunk extends BaseChunk {
  type: ChunkType.CODE_DELTA
  code: string
  language?: string
}

export interface CodeCompleteChunk extends BaseChunk {
  type: ChunkType.CODE_COMPLETE
  code: string
  language?: string
}

// ==================== Tool Call Chunks ====================

export interface ToolCallCreatedChunk extends BaseChunk {
  type: ChunkType.TOOL_CALL_CREATED
  toolCallId: string
  toolName: string
}

export interface ToolCallDeltaChunk extends BaseChunk {
  type: ChunkType.TOOL_CALL_DELTA
  toolCallId: string
  argumentsDelta: string
}

export interface ToolCallCompleteChunk extends BaseChunk {
  type: ChunkType.TOOL_CALL_COMPLETE
  toolCallId: string
  toolName: string
  arguments: Record<string, unknown>
}

// ==================== Tool Result Chunks ====================

export interface ToolResultStartChunk extends BaseChunk {
  type: ChunkType.TOOL_RESULT_START
  toolCallId: string
}

export interface ToolResultDeltaChunk extends BaseChunk {
  type: ChunkType.TOOL_RESULT_DELTA
  toolCallId: string
  content: string
}

export interface ToolResultCompleteChunk extends BaseChunk {
  type: ChunkType.TOOL_RESULT_COMPLETE
  toolCallId: string
  content: string
  isError?: boolean
}

// ==================== Web Search Chunks ====================

export interface WebSearchStartChunk extends BaseChunk {
  type: ChunkType.WEB_SEARCH_START
  query?: string
}

export interface WebSearchInProgressChunk extends BaseChunk {
  type: ChunkType.WEB_SEARCH_IN_PROGRESS
  query?: string
  provider?: string
}

export interface WebSearchCompleteChunk extends BaseChunk {
  type: ChunkType.WEB_SEARCH_COMPLETE
  results: WebSearchResult[]
}

export interface WebSearchResult {
  title: string
  url: string
  snippet?: string
  favicon?: string
  publishedDate?: string
}

// ==================== Knowledge Search Chunks ====================

export interface KnowledgeSearchStartChunk extends BaseChunk {
  type: ChunkType.KNOWLEDGE_SEARCH_START
  query?: string
}

export interface KnowledgeSearchInProgressChunk extends BaseChunk {
  type: ChunkType.KNOWLEDGE_SEARCH_IN_PROGRESS
}

export interface KnowledgeSearchCompleteChunk extends BaseChunk {
  type: ChunkType.KNOWLEDGE_SEARCH_COMPLETE
  references: KnowledgeReference[]
}

export interface KnowledgeReference {
  id: string
  content: string
  source: string
  score?: number
  metadata?: Record<string, unknown>
}

// ==================== Citation Chunks ====================

export interface CitationCreatedChunk extends BaseChunk {
  type: ChunkType.CITATION_CREATED
  citations: Citation[]
}

export interface CitationDeltaChunk extends BaseChunk {
  type: ChunkType.CITATION_DELTA
  citation: Citation
}

export interface CitationCompleteChunk extends BaseChunk {
  type: ChunkType.CITATION_COMPLETE
  citations: Citation[]
}

export interface Citation {
  index: number
  url?: string
  title?: string
  snippet?: string
  source?: string
}

// ==================== Image Chunks ====================

export interface ImageCreatedChunk extends BaseChunk {
  type: ChunkType.IMAGE_CREATED
}

export interface ImageDeltaChunk extends BaseChunk {
  type: ChunkType.IMAGE_DELTA
  image: {
    type: 'base64' | 'url'
    data: string
  }
}

export interface ImageCompleteChunk extends BaseChunk {
  type: ChunkType.IMAGE_COMPLETE
  images: Array<{
    type: 'base64' | 'url'
    data: string
  }>
}

// ==================== Artifact Chunks ====================

export interface ArtifactCreatedChunk extends BaseChunk {
  type: ChunkType.ARTIFACT_CREATED
  artifactId: string
  artifactType: string
  title?: string
}

export interface ArtifactDeltaChunk extends BaseChunk {
  type: ChunkType.ARTIFACT_DELTA
  artifactId: string
  content: string
}

export interface ArtifactCompleteChunk extends BaseChunk {
  type: ChunkType.ARTIFACT_COMPLETE
  artifactId: string
  content: string
}

// ==================== Progress Chunks ====================

export interface ProgressUpdateChunk extends BaseChunk {
  type: ChunkType.PROGRESS_UPDATE
  operation: string
  percent?: number
  message?: string
}

// ==================== Usage Chunks ====================

export interface UsageUpdateChunk extends BaseChunk {
  type: ChunkType.USAGE_UPDATE
  usage: {
    promptTokens?: number
    completionTokens?: number
    totalTokens?: number
    thinkingTokens?: number
    cachedTokens?: number
  }
}

// ==================== Error Chunk ====================

export interface ErrorChunk extends BaseChunk {
  type: ChunkType.ERROR
  error: {
    code: string
    message: string
    status?: number
    retryable?: boolean
    i18nKey?: string
  }
}

// ==================== Done Chunk ====================

export interface DoneChunk extends BaseChunk {
  type: ChunkType.DONE
  finishReason?: 'stop' | 'length' | 'tool_calls' | 'content_filter' | 'error'
  usage?: {
    promptTokens: number
    completionTokens: number
    totalTokens: number
  }
}

// ==================== Raw Chunk ====================

export interface RawChunk extends BaseChunk {
  type: ChunkType.RAW
  content: unknown
  metadata?: Record<string, unknown>
}

// ==================== Union Type ====================

export type StreamChunk =
  // Text
  | TextStartChunk
  | TextDeltaChunk
  | TextCompleteChunk
  // Thinking
  | ThinkingStartChunk
  | ThinkingDeltaChunk
  | ThinkingCompleteChunk
  // Code
  | CodeStartChunk
  | CodeDeltaChunk
  | CodeCompleteChunk
  // Tool calls
  | ToolCallCreatedChunk
  | ToolCallDeltaChunk
  | ToolCallCompleteChunk
  // Tool results
  | ToolResultStartChunk
  | ToolResultDeltaChunk
  | ToolResultCompleteChunk
  // Web search
  | WebSearchStartChunk
  | WebSearchInProgressChunk
  | WebSearchCompleteChunk
  // Knowledge search
  | KnowledgeSearchStartChunk
  | KnowledgeSearchInProgressChunk
  | KnowledgeSearchCompleteChunk
  // Citations
  | CitationCreatedChunk
  | CitationDeltaChunk
  | CitationCompleteChunk
  // Images
  | ImageCreatedChunk
  | ImageDeltaChunk
  | ImageCompleteChunk
  // Artifacts
  | ArtifactCreatedChunk
  | ArtifactDeltaChunk
  | ArtifactCompleteChunk
  // Progress
  | ProgressUpdateChunk
  // Usage
  | UsageUpdateChunk
  // Error
  | ErrorChunk
  // Done
  | DoneChunk
  // Raw
  | RawChunk

// ==================== Helper Functions ====================

/**
 * Create a text delta chunk
 */
export function createTextDelta(text: string): TextDeltaChunk {
  return {
    type: ChunkType.TEXT_DELTA,
    text,
    timestamp: Date.now(),
  }
}

/**
 * Create a thinking delta chunk
 */
export function createThinkingDelta(text: string, thinkingMs?: number): ThinkingDeltaChunk {
  return {
    type: ChunkType.THINKING_DELTA,
    text,
    thinkingMs,
    timestamp: Date.now(),
  }
}

/**
 * Create an error chunk
 */
export function createErrorChunk(
  code: string,
  message: string,
  options?: { status?: number; retryable?: boolean; i18nKey?: string }
): ErrorChunk {
  return {
    type: ChunkType.ERROR,
    error: {
      code,
      message,
      status: options?.status,
      retryable: options?.retryable,
      i18nKey: options?.i18nKey,
    },
    timestamp: Date.now(),
  }
}

/**
 * Create a done chunk
 */
export function createDoneChunk(
  finishReason?: DoneChunk['finishReason'],
  usage?: DoneChunk['usage']
): DoneChunk {
  return {
    type: ChunkType.DONE,
    finishReason,
    usage,
    timestamp: Date.now(),
  }
}

/**
 * Check if chunk is a content chunk (text, thinking, code)
 */
export function isContentChunk(chunk: StreamChunk): boolean {
  return [
    ChunkType.TEXT_DELTA,
    ChunkType.TEXT_COMPLETE,
    ChunkType.THINKING_DELTA,
    ChunkType.THINKING_COMPLETE,
    ChunkType.CODE_DELTA,
    ChunkType.CODE_COMPLETE,
  ].includes(chunk.type)
}

/**
 * Check if chunk is a terminal chunk (done or error)
 */
export function isTerminalChunk(chunk: StreamChunk): boolean {
  return chunk.type === ChunkType.DONE || chunk.type === ChunkType.ERROR
}

/**
 * Extract text content from chunk if available
 */
export function getChunkText(chunk: StreamChunk): string | undefined {
  if ('text' in chunk) return chunk.text
  if ('code' in chunk) return chunk.code
  if ('content' in chunk && typeof chunk.content === 'string') return chunk.content
  return undefined
}
