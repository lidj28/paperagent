/**
 * AI Executor Service
 * Middleware-based request handling aligned with Cherry-Studio
 */

import type { Provider, Model } from '@/types/provider'
import type { Tool, ToolCall } from '@/types/tool'
import type { MessageBlock } from '@/types/message'

// ==================== Request/Response Types ====================

export interface AiRequest {
  /** Messages to send */
  messages: AiMessage[]
  /** Model to use */
  model: Model
  /** Provider configuration */
  provider: Provider
  /** Available tools */
  tools?: Tool[]
  /** Temperature (0-2) */
  temperature?: number
  /** Max tokens */
  maxTokens?: number
  /** System prompt override */
  systemPrompt?: string
  /** Abort signal */
  signal?: AbortSignal
  /** Knowledge base IDs for RAG */
  knowledgeBaseIds?: string[]
  /** Enable web search */
  webSearchEnabled?: boolean
  /**
   * Thinking/reasoning options
   * - For Anthropic: enables extended_thinking with budget_tokens
   * - For OpenAI o1/o3: sets reasoning_effort level
   */
  thinking?: ThinkingOptions
}

/** Reasoning intensity levels (Cherry-Studio style) */
export type ReasoningEffort = 'off' | 'low' | 'medium' | 'high' | 'very_high'

export interface ThinkingOptions {
  /** Whether thinking is enabled */
  enabled: boolean
  /** Reasoning intensity level */
  effort?: ReasoningEffort
  /** Budget tokens for extended thinking (Anthropic) */
  budgetTokens?: number
}

export interface AiMessage {
  role: 'user' | 'assistant' | 'system'
  content: string | AiContentBlock[]
}

export interface AiContentBlock {
  type: 'text' | 'image' | 'tool_use' | 'tool_result'
  text?: string
  imageUrl?: string
  toolUseId?: string
  toolName?: string
  toolInput?: Record<string, unknown>
  toolResult?: unknown
  isError?: boolean
}

export interface AiResponse {
  /** Response ID */
  id: string
  /** Model used */
  model: string
  /** Response content */
  content: string
  /** Message blocks */
  blocks: MessageBlock[]
  /** Tool calls */
  toolCalls?: ToolCall[]
  /** Token usage */
  usage?: {
    promptTokens: number
    completionTokens: number
    totalTokens: number
  }
  /** Finish reason */
  finishReason?: 'stop' | 'length' | 'tool_calls' | 'error'
}

// ==================== Chunk Types ====================

export type ChunkType =
  | 'text'
  | 'thinking'
  | 'tool_call'
  | 'tool_result'
  | 'citation'
  | 'web_search'
  | 'error'
  | 'usage'
  | 'done'

export interface StreamChunk {
  type: ChunkType
  /** Text content delta */
  content?: string
  /** Tool call data */
  toolCall?: Partial<ToolCall>
  /** Web search results */
  webSearch?: { query: string; results: unknown[] }
  /** Token usage */
  usage?: AiResponse['usage']
  /** Error message */
  error?: string
  /** Is final chunk */
  done?: boolean
  /** Thinking elapsed time in milliseconds (for UI timer) */
  thinkingMillsec?: number
  /** Thinking status: 'start' | 'streaming' | 'complete' */
  thinkingStatus?: 'start' | 'streaming' | 'complete'
}

// ==================== Middleware Types ====================

export type MiddlewareNext = (request: AiRequest) => Promise<AiResponse>

export type Middleware = (
  request: AiRequest,
  next: MiddlewareNext
) => Promise<AiResponse>

export type StreamMiddlewareNext = (
  request: AiRequest,
  onChunk: (chunk: StreamChunk) => void
) => Promise<AiResponse>

export type StreamMiddleware = (
  request: AiRequest,
  onChunk: (chunk: StreamChunk) => void,
  next: StreamMiddlewareNext
) => Promise<AiResponse>

// ==================== Executor Class ====================

export class AiExecutor {
  private middlewares: Middleware[] = []
  private streamMiddlewares: StreamMiddleware[] = []

  /**
   * Add a middleware
   */
  use(middleware: Middleware): this {
    this.middlewares.push(middleware)
    return this
  }

  /**
   * Add a stream middleware
   */
  useStream(middleware: StreamMiddleware): this {
    this.streamMiddlewares.push(middleware)
    return this
  }

  /**
   * Execute a non-streaming request
   */
  async execute(request: AiRequest): Promise<AiResponse> {
    const chain = this.buildChain(this.middlewares, this.executeCore.bind(this))
    return chain(request)
  }

  /**
   * Execute a streaming request
   */
  async stream(
    request: AiRequest,
    onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    const chain = this.buildStreamChain(
      this.streamMiddlewares,
      this.streamCore.bind(this)
    )
    return chain(request, onChunk)
  }

  /**
   * Build middleware chain
   */
  private buildChain(
    middlewares: Middleware[],
    core: MiddlewareNext
  ): MiddlewareNext {
    return middlewares.reduceRight<MiddlewareNext>(
      (next, middleware) => (req) => middleware(req, next),
      core
    )
  }

  /**
   * Build stream middleware chain
   */
  private buildStreamChain(
    middlewares: StreamMiddleware[],
    core: StreamMiddlewareNext
  ): StreamMiddlewareNext {
    return middlewares.reduceRight<StreamMiddlewareNext>(
      (next, middleware) => (req, onChunk) => middleware(req, onChunk, next),
      core
    )
  }

  /**
   * Core execution (to be overridden by provider adapters)
   */
  protected async executeCore(_request: AiRequest): Promise<AiResponse> {
    // Default implementation - should be overridden
    throw new Error('executeCore not implemented')
  }

  /**
   * Core streaming (to be overridden by provider adapters)
   */
  protected async streamCore(
    _request: AiRequest,
    _onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    // Default implementation - should be overridden
    throw new Error('streamCore not implemented')
  }
}

// ==================== Built-in Middlewares ====================

/**
 * Logging middleware
 */
export function loggingMiddleware(): Middleware {
  return async (request, next) => {
    const startTime = Date.now()
    console.log('[AI] Request:', {
      model: request.model.id,
      provider: request.provider.type,
      messageCount: request.messages.length,
      tools: request.tools?.length || 0,
    })

    try {
      const response = await next(request)
      console.log('[AI] Response:', {
        model: response.model,
        usage: response.usage,
        duration: Date.now() - startTime,
      })
      return response
    } catch (error) {
      console.error('[AI] Error:', error)
      throw error
    }
  }
}

/**
 * Abort handling middleware
 */
export function abortMiddleware(): Middleware {
  return async (request, next) => {
    if (request.signal?.aborted) {
      throw new Error('Request aborted')
    }

    return next(request)
  }
}

/**
 * Tool injection middleware
 */
export function toolInjectionMiddleware(tools: Tool[]): Middleware {
  return async (request, next) => {
    const enabledTools = tools.filter((t) => t.enabled)
    return next({
      ...request,
      tools: [...(request.tools || []), ...enabledTools],
    })
  }
}

/**
 * Retry middleware with exponential backoff
 */
export function retryMiddleware(maxRetries = 3, baseDelay = 1000): Middleware {
  return async (request, next) => {
    let lastError: Error | null = null

    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      try {
        return await next(request)
      } catch (error) {
        lastError = error as Error

        // Don't retry on abort
        if (request.signal?.aborted) {
          throw error
        }

        // Don't retry on certain errors
        if (isNonRetryableError(error)) {
          throw error
        }

        if (attempt < maxRetries) {
          const delay = baseDelay * Math.pow(2, attempt)
          await sleep(delay)
        }
      }
    }

    throw lastError
  }
}

// ==================== Stream Middlewares ====================

/**
 * Stream logging middleware
 */
export function streamLoggingMiddleware(): StreamMiddleware {
  return async (request, onChunk, next) => {
    const startTime = Date.now()
    let chunkCount = 0

    console.log('[AI Stream] Start:', {
      model: request.model.id,
      provider: request.provider.type,
    })

    const response = await next(request, (chunk) => {
      chunkCount++
      onChunk(chunk)
    })

    console.log('[AI Stream] Complete:', {
      chunks: chunkCount,
      duration: Date.now() - startTime,
      usage: response.usage,
    })

    return response
  }
}

/**
 * Smooth streaming middleware (character-level animation)
 */
export function smoothStreamMiddleware(
  charsPerFrame = 3,
  frameDelay = 16
): StreamMiddleware {
  return async (request, onChunk, next) => {
    let buffer = ''
    let isProcessing = false

    const flushBuffer = async () => {
      if (isProcessing || buffer.length === 0) return
      isProcessing = true

      while (buffer.length > 0) {
        const chars = buffer.slice(0, charsPerFrame)
        buffer = buffer.slice(charsPerFrame)
        onChunk({ type: 'text', content: chars })
        await sleep(frameDelay)
      }

      isProcessing = false
    }

    const response = await next(request, (chunk) => {
      if (chunk.type === 'text' && chunk.content) {
        buffer += chunk.content
        flushBuffer()
      } else {
        // Pass through non-text chunks immediately
        onChunk(chunk)
      }
    })

    // Flush remaining buffer
    while (buffer.length > 0) {
      await flushBuffer()
      await sleep(frameDelay)
    }

    return response
  }
}

// ==================== Helper Functions ====================

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function isNonRetryableError(error: unknown): boolean {
  if (error instanceof Error) {
    const message = error.message.toLowerCase()
    return (
      message.includes('invalid api key') ||
      message.includes('unauthorized') ||
      message.includes('forbidden') ||
      message.includes('not found') ||
      message.includes('aborted')
    )
  }
  return false
}

// ==================== Factory Function ====================

/**
 * Create a configured AI executor
 */
export function createAiExecutor(options?: {
  enableLogging?: boolean
  enableRetry?: boolean
  maxRetries?: number
  tools?: Tool[]
}): AiExecutor {
  const executor = new AiExecutor()

  // Add middlewares based on options
  if (options?.enableLogging) {
    executor.use(loggingMiddleware())
    executor.useStream(streamLoggingMiddleware())
  }

  executor.use(abortMiddleware())

  if (options?.enableRetry) {
    executor.use(retryMiddleware(options.maxRetries))
  }

  if (options?.tools?.length) {
    executor.use(toolInjectionMiddleware(options.tools))
  }

  return executor
}
