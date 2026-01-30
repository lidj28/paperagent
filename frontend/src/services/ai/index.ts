/**
 * AI Service Index
 * Main entry point for AI functionality
 */

export * from './executor'
export * from './adapters'
export * from './middleware'

import type { Provider, Model } from '@/types/provider'
import type { Tool } from '@/types/tool'
import type { AiRequest, AiResponse, StreamChunk } from './executor'
import {
  createAiExecutor,
  loggingMiddleware,
  abortMiddleware,
  retryMiddleware,
  streamLoggingMiddleware,
  smoothStreamMiddleware,
} from './executor'
import { createAdapter } from './adapters'
import {
  rateLimitMiddleware,
  systemPromptMiddleware,
  ragMiddleware,
  webSearchMiddleware,
  toolExecutionMiddleware,
  citationStreamMiddleware,
  thinkingStreamMiddleware,
  errorHandlingStreamMiddleware,
  type KnowledgeRetriever,
  type WebSearcher,
  type ToolExecutor,
} from './middleware'

// Re-export middleware types
export type { KnowledgeRetriever, WebSearcher, ToolExecutor }

// ==================== Main AI Service ====================

export interface AiServiceOptions {
  /** Enable request/response logging */
  enableLogging?: boolean
  /** Enable automatic retry on failure */
  enableRetry?: boolean
  /** Max retry attempts */
  maxRetries?: number
  /** Enable smooth character-level streaming */
  smoothStreaming?: boolean
  /** Characters per frame for smooth streaming */
  charsPerFrame?: number
}

/**
 * Main AI service for chat completions
 */
export class AiService {
  private options: AiServiceOptions

  constructor(options: AiServiceOptions = {}) {
    this.options = {
      enableLogging: false,
      enableRetry: true,
      maxRetries: 3,
      smoothStreaming: true,
      charsPerFrame: 5,
      ...options,
    }
  }

  /**
   * Send a chat completion request (non-streaming)
   */
  async chat(
    provider: Provider,
    model: Model,
    request: Omit<AiRequest, 'provider' | 'model'>
  ): Promise<AiResponse> {
    const adapter = createAdapter(provider, model)

    // Apply middlewares
    if (this.options.enableLogging) {
      adapter.use(loggingMiddleware())
    }
    adapter.use(abortMiddleware())
    if (this.options.enableRetry) {
      adapter.use(retryMiddleware(this.options.maxRetries))
    }

    return adapter.execute({
      ...request,
      provider,
      model,
    })
  }

  /**
   * Send a streaming chat completion request
   */
  async stream(
    provider: Provider,
    model: Model,
    request: Omit<AiRequest, 'provider' | 'model'>,
    onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    const adapter = createAdapter(provider, model)

    // Apply middlewares
    if (this.options.enableLogging) {
      adapter.use(loggingMiddleware())
      adapter.useStream(streamLoggingMiddleware())
    }
    adapter.use(abortMiddleware())
    if (this.options.enableRetry) {
      adapter.use(retryMiddleware(this.options.maxRetries))
    }
    if (this.options.smoothStreaming) {
      adapter.useStream(smoothStreamMiddleware(this.options.charsPerFrame))
    }

    return adapter.stream(
      {
        ...request,
        provider,
        model,
      },
      onChunk
    )
  }
}

// ==================== Singleton Instance ====================

let aiServiceInstance: AiService | null = null

/**
 * Get the singleton AI service instance
 */
export function getAiService(options?: AiServiceOptions): AiService {
  if (!aiServiceInstance) {
    aiServiceInstance = new AiService(options)
  }
  return aiServiceInstance
}

/**
 * Reset the AI service instance (for testing)
 */
export function resetAiService(): void {
  aiServiceInstance = null
}
