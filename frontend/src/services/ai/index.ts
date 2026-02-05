/**
 * AI Service Index
 * Main entry point for AI functionality
 */

// Export from executor (primary source)
export {
  loggingMiddleware,
  abortMiddleware,
  retryMiddleware,
  streamLoggingMiddleware,
  smoothStreamMiddleware,
} from './executor'

// Export types separately for isolatedModules compatibility
export type {
  ChunkType,
  StreamChunk,
  AiRequest,
  AiResponse,
  AiMessage,
  ReasoningEffort,
  ThinkingOptions,
} from './executor'

// Export adapters
export * from './adapters'

// Export middleware (excluding duplicates)
export type {
  KnowledgeRetriever,
  WebSearcher,
  ToolExecutor,
} from './middleware'

// Module 0: Core infrastructure
export * from './errors'
export * from './chunks'
export * from './logger'
export * from './reasoning'

import type { Provider, Model } from '@/types/provider'
import type { AiRequest, AiResponse, StreamChunk } from './executor'
import {
  loggingMiddleware,
  abortMiddleware,
  retryMiddleware,
  streamLoggingMiddleware,
  smoothStreamMiddleware,
} from './executor'
import { createAdapter } from './adapters'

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
