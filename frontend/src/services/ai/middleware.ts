/**
 * AI Middleware Collection
 * Cherry-Studio inspired middleware for request/response processing
 */

import type { AiRequest, AiResponse, Middleware, StreamMiddleware, StreamChunk, AiMessage } from './executor'
import type { Tool, ToolCall } from '@/types/tool'

// ==================== Rate Limiting Middleware ====================

interface RateLimitState {
  lastRequestTime: number
  requestCount: number
  windowStart: number
}

const rateLimitStates = new Map<string, RateLimitState>()

/**
 * Rate limiting middleware
 * Prevents exceeding provider rate limits
 */
export function rateLimitMiddleware(requestsPerMinute = 60): Middleware {
  return async (request, next) => {
    const providerId = request.provider.id
    const now = Date.now()
    const windowMs = 60 * 1000

    let state = rateLimitStates.get(providerId) || {
      lastRequestTime: 0,
      requestCount: 0,
      windowStart: now,
    }

    // Reset window if needed
    if (now - state.windowStart > windowMs) {
      state = { lastRequestTime: now, requestCount: 0, windowStart: now }
    }

    // Check if we've exceeded the rate limit
    if (state.requestCount >= requestsPerMinute) {
      const waitTime = windowMs - (now - state.windowStart)
      if (waitTime > 0) {
        await sleep(waitTime)
        state = { lastRequestTime: Date.now(), requestCount: 0, windowStart: Date.now() }
      }
    }

    state.requestCount++
    state.lastRequestTime = now
    rateLimitStates.set(providerId, state)

    return next(request)
  }
}

// ==================== System Prompt Middleware ====================

/**
 * Injects or modifies system prompt
 */
export function systemPromptMiddleware(
  getSystemPrompt: (request: AiRequest) => string | undefined
): Middleware {
  return async (request, next) => {
    const systemPrompt = getSystemPrompt(request) || request.systemPrompt
    if (!systemPrompt) return next(request)

    const messages: AiMessage[] = [
      { role: 'system', content: systemPrompt },
      ...request.messages.filter(m => m.role !== 'system'),
    ]

    return next({ ...request, messages })
  }
}

// ==================== Knowledge Base (RAG) Middleware ====================

export interface KnowledgeRetrievalResult {
  content: string
  source: string
  score: number
}

export interface KnowledgeRetriever {
  search(query: string, kbIds: string[], topK?: number): Promise<KnowledgeRetrievalResult[]>
}

/**
 * RAG middleware - retrieves relevant knowledge and injects into context
 */
export function ragMiddleware(
  retriever: KnowledgeRetriever,
  options?: {
    topK?: number
    minScore?: number
    contextTemplate?: (results: KnowledgeRetrievalResult[]) => string
  }
): Middleware {
  const topK = options?.topK ?? 5
  const minScore = options?.minScore ?? 0.5
  const contextTemplate = options?.contextTemplate ?? defaultContextTemplate

  return async (request, next) => {
    if (!request.knowledgeBaseIds?.length) {
      return next(request)
    }

    // Get the last user message as query
    const lastUserMessage = [...request.messages]
      .reverse()
      .find(m => m.role === 'user')

    if (!lastUserMessage) return next(request)

    const query = typeof lastUserMessage.content === 'string'
      ? lastUserMessage.content
      : lastUserMessage.content
          .filter(b => b.type === 'text')
          .map(b => b.text)
          .join(' ')

    // Retrieve relevant knowledge
    const results = await retriever.search(query, request.knowledgeBaseIds, topK)
    const filtered = results.filter(r => r.score >= minScore)

    if (filtered.length === 0) {
      return next(request)
    }

    // Inject knowledge context
    const contextMsg = contextTemplate(filtered)
    const enhancedMessages: AiMessage[] = [
      ...request.messages.slice(0, -1), // All messages except last
      { role: 'user', content: `${contextMsg}\n\n${query}` },
    ]

    return next({ ...request, messages: enhancedMessages })
  }
}

function defaultContextTemplate(results: KnowledgeRetrievalResult[]): string {
  const sections = results.map((r, i) =>
    `[${i + 1}] ${r.source}\n${r.content}`
  ).join('\n\n')

  return `参考以下相关资料回答问题:\n\n${sections}\n\n用户问题:`
}

// ==================== Web Search Middleware ====================

export interface WebSearchResult {
  title: string
  url: string
  snippet: string
}

export interface WebSearcher {
  search(query: string): Promise<WebSearchResult[]>
  analyzeIntent?(query: string): Promise<{ needsSearch: boolean; searchQuery?: string }>
}

/**
 * Web search middleware - performs web search and injects results
 */
export function webSearchMiddleware(
  searcher: WebSearcher,
  options?: {
    maxResults?: number
    contextTemplate?: (results: WebSearchResult[]) => string
  }
): Middleware {
  const maxResults = options?.maxResults ?? 5
  const contextTemplate = options?.contextTemplate ?? defaultSearchTemplate

  return async (request, next) => {
    if (!request.webSearchEnabled) {
      return next(request)
    }

    // Get last user message as query
    const lastUserMessage = [...request.messages]
      .reverse()
      .find(m => m.role === 'user')

    if (!lastUserMessage) return next(request)

    const query = typeof lastUserMessage.content === 'string'
      ? lastUserMessage.content
      : lastUserMessage.content
          .filter(b => b.type === 'text')
          .map(b => b.text)
          .join(' ')

    // Optionally analyze intent
    let searchQuery = query
    if (searcher.analyzeIntent) {
      const intent = await searcher.analyzeIntent(query)
      if (!intent.needsSearch) {
        return next(request)
      }
      searchQuery = intent.searchQuery || query
    }

    // Perform search
    const results = await searcher.search(searchQuery)
    const topResults = results.slice(0, maxResults)

    if (topResults.length === 0) {
      return next(request)
    }

    // Inject search context
    const contextMsg = contextTemplate(topResults)
    const enhancedMessages: AiMessage[] = [
      ...request.messages.slice(0, -1),
      { role: 'user', content: `${contextMsg}\n\n${query}` },
    ]

    return next({ ...request, messages: enhancedMessages })
  }
}

function defaultSearchTemplate(results: WebSearchResult[]): string {
  const sections = results.map((r, i) =>
    `[${i + 1}] ${r.title}\n${r.url}\n${r.snippet}`
  ).join('\n\n')

  return `以下是最新的网络搜索结果，请参考回答:\n\n${sections}\n\n用户问题:`
}

// ==================== Tool Execution Middleware ====================

export interface ToolExecutor {
  execute(toolCall: ToolCall): Promise<{ result: unknown; error?: string }>
  shouldApprove?(toolCall: ToolCall): Promise<boolean>
}

/**
 * Tool execution middleware - handles tool calls and recursive execution
 */
export function toolExecutionMiddleware(
  executor: ToolExecutor,
  options?: {
    maxRecursion?: number
    onToolCall?: (toolCall: ToolCall) => void
    onToolResult?: (toolCall: ToolCall, result: unknown) => void
  }
): Middleware {
  const maxRecursion = options?.maxRecursion ?? 5

  return async (request, next) => {
    let currentRequest = request
    let recursionCount = 0

    while (recursionCount < maxRecursion) {
      const response = await next(currentRequest)

      // No tool calls, return response
      if (!response.toolCalls?.length || response.finishReason !== 'tool_calls') {
        return response
      }

      // Execute tool calls
      const toolResults: AiMessage[] = []

      for (const toolCall of response.toolCalls) {
        options?.onToolCall?.(toolCall)

        // Check approval if needed
        if (executor.shouldApprove) {
          const approved = await executor.shouldApprove(toolCall)
          if (!approved) {
            toolResults.push({
              role: 'user',
              content: [{
                type: 'tool_result',
                toolUseId: toolCall.id,
                toolResult: 'Tool call was rejected by user',
                isError: true,
              }],
            })
            continue
          }
        }

        // Execute tool
        const { result, error } = await executor.execute(toolCall)
        options?.onToolResult?.(toolCall, result)

        toolResults.push({
          role: 'user',
          content: [{
            type: 'tool_result',
            toolUseId: toolCall.id,
            toolResult: error || result,
            isError: !!error,
          }],
        })
      }

      // Add assistant message with tool use, then tool results
      const assistantMsg: AiMessage = {
        role: 'assistant',
        content: response.toolCalls.map(tc => ({
          type: 'tool_use' as const,
          toolUseId: tc.id,
          toolName: tc.toolName,
          toolInput: tc.arguments as Record<string, unknown>,
        })),
      }

      currentRequest = {
        ...currentRequest,
        messages: [...currentRequest.messages, assistantMsg, ...toolResults],
      }

      recursionCount++
    }

    // Max recursion reached
    throw new Error(`Tool execution exceeded maximum recursion depth of ${maxRecursion}`)
  }
}

// ==================== Stream Middlewares ====================

/**
 * Citation extraction middleware
 * Extracts [1], [2] style citations from response
 */
export function citationStreamMiddleware(
  onCitation?: (citations: Array<{ index: number; text: string }>) => void
): StreamMiddleware {
  return async (request, onChunk, next) => {
    const citations: Array<{ index: number; text: string }> = []
    const citationRegex = /\[(\d+)\]/g

    const response = await next(request, (chunk) => {
      if (chunk.type === 'text' && chunk.content) {
        // Extract citations from text
        let match
        while ((match = citationRegex.exec(chunk.content)) !== null) {
          const index = parseInt(match[1], 10)
          if (!citations.find(c => c.index === index)) {
            citations.push({ index, text: match[0] })
          }
        }
      }
      onChunk(chunk)
    })

    if (citations.length > 0) {
      onCitation?.(citations)
      onChunk({ type: 'citation', content: JSON.stringify(citations) })
    }

    return response
  }
}

/**
 * Thinking block extraction middleware
 * Extracts <thinking>...</thinking> blocks for extended thinking models
 */
export function thinkingStreamMiddleware(): StreamMiddleware {
  return async (request, onChunk, next) => {
    let inThinking = false
    let thinkingContent = ''

    const response = await next(request, (chunk) => {
      if (chunk.type !== 'text' || !chunk.content) {
        onChunk(chunk)
        return
      }

      let content = chunk.content

      // Check for thinking start
      const startMatch = content.match(/<thinking>/)
      if (startMatch && !inThinking) {
        inThinking = true
        const beforeThinking = content.slice(0, startMatch.index)
        if (beforeThinking) {
          onChunk({ type: 'text', content: beforeThinking })
        }
        content = content.slice((startMatch.index || 0) + 10)
      }

      // Check for thinking end
      const endMatch = content.match(/<\/thinking>/)
      if (endMatch && inThinking) {
        thinkingContent += content.slice(0, endMatch.index)
        onChunk({ type: 'thinking', content: thinkingContent })
        thinkingContent = ''
        inThinking = false
        content = content.slice((endMatch.index || 0) + 11)
      }

      if (inThinking) {
        thinkingContent += content
      } else if (content) {
        onChunk({ type: 'text', content })
      }
    })

    // Handle unclosed thinking block
    if (inThinking && thinkingContent) {
      onChunk({ type: 'thinking', content: thinkingContent })
    }

    return response
  }
}

/**
 * Error handling stream middleware
 */
export function errorHandlingStreamMiddleware(
  onError?: (error: Error) => void
): StreamMiddleware {
  return async (request, onChunk, next) => {
    try {
      return await next(request, onChunk)
    } catch (error) {
      const err = error instanceof Error ? error : new Error(String(error))
      onError?.(err)
      onChunk({ type: 'error', error: err.message })
      throw err
    }
  }
}

// ==================== Helpers ====================

function sleep(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms))
}
