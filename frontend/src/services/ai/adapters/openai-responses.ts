/**
 * OpenAI Responses API Adapter
 * Handles OpenAI o1/o3/gpt-5+ models via the /v1/responses endpoint
 *
 * Key differences from Chat Completions API:
 * - Endpoint: /v1/responses (not /v1/chat/completions)
 * - Request body: uses 'input' instead of 'messages', 'max_output_tokens' instead of 'max_tokens'
 * - Streaming: uses different event types (response.output_text.delta, response.completed)
 */

import type { Provider, Model } from '@/types/provider'
import type { Tool, ToolCall } from '@/types/tool'
import { MessageBlockType } from '@/types/message'
import {
  AiExecutor,
  type AiRequest,
  type AiResponse,
  type AiMessage,
  type StreamChunk,
  type ReasoningEffort,
} from '../executor'
import { isReasoningModel } from '../reasoning'

// ==================== OpenAI Responses Types ====================

interface OpenAIResponsesMessage {
  role: 'system' | 'user' | 'assistant' | 'developer'
  content: string | OpenAIResponsesContentPart[]
}

interface OpenAIResponsesContentPart {
  type: 'input_text' | 'input_image' | 'input_file'
  text?: string
  image_url?: string
  filename?: string
  file_data?: string // Base64
}

interface OpenAIResponsesTool {
  type: 'function'
  function: {
    name: string
    description: string
    parameters: Record<string, unknown>
  }
}

interface OpenAIResponsesRequest {
  model: string
  input: OpenAIResponsesMessage[]
  tools?: OpenAIResponsesTool[]
  temperature?: number
  max_output_tokens?: number
  stream?: boolean
  service_tier?: string
  reasoning?: {
    effort?: 'low' | 'medium' | 'high'
  }
}

interface OpenAIResponsesResponse {
  id: string
  object: string
  created_at: number
  status: string
  output: Array<{
    type: 'message'
    role: string
    content: Array<{
      type: 'output_text'
      text: string
    }>
  }>
  usage?: {
    input_tokens: number
    output_tokens: number
    total_tokens: number
  }
}

// Streaming event types
interface ResponsesStreamEvent {
  type: string
  response?: OpenAIResponsesResponse
  delta?: string
  output_index?: number
  content_index?: number
  item?: unknown
  part?: unknown
}

// ==================== Adapter Class ====================

export class OpenAIResponsesAdapter extends AiExecutor {
  constructor(
    private provider: Provider,
    private model: Model
  ) {
    super()
  }

  /**
   * Convert internal messages to Responses API format
   */
  /**
   * Map reasoning effort to OpenAI Responses API reasoning.effort parameter
   * Uses the same effort levels as the shared reasoning helper
   */
  private mapReasoningEffort(effort?: ReasoningEffort): 'low' | 'medium' | 'high' | undefined {
    // Only apply reasoning for models that support it
    if (!isReasoningModel(this.model.id)) {
      return undefined
    }

    switch (effort) {
      case 'off': return undefined
      case 'low': return 'low'
      case 'medium': return 'medium'
      case 'high': return 'high'
      case 'very_high': return 'high' // OpenAI Responses API max is 'high'
      default: return 'medium'
    }
  }

  private convertMessages(messages: AiMessage[]): OpenAIResponsesMessage[] {
    return messages.map((msg) => {
      // Map system role to developer for Responses API compatibility
      const role = msg.role === 'system' ? 'developer' : msg.role

      if (typeof msg.content === 'string') {
        return {
          role: role as OpenAIResponsesMessage['role'],
          content: msg.content,
        }
      }

      // Handle content blocks - convert to Responses API format
      const parts: OpenAIResponsesContentPart[] = msg.content.map((block) => {
        if (block.type === 'text') {
          return { type: 'input_text', text: block.text || '' }
        }
        if (block.type === 'image') {
          return { type: 'input_image', image_url: block.imageUrl || '' }
        }
        return { type: 'input_text', text: '' }
      })

      return {
        role: role as OpenAIResponsesMessage['role'],
        content: parts,
      }
    })
  }

  /**
   * Convert tools to Responses API format
   */
  private convertTools(tools: Tool[]): OpenAIResponsesTool[] {
    return tools.map((tool) => ({
      type: 'function',
      function: {
        name: tool.name,
        description: tool.description,
        parameters: tool.inputSchema as unknown as Record<string, unknown>,
      },
    }))
  }

  /**
   * Build API URL for Responses endpoint
   */
  private getApiUrl(): string {
    let host = this.provider.apiHost
    if (host.endsWith('/')) {
      host = host.slice(0, -1)
    }
    // If host already ends with /v1, just append /responses
    if (host.endsWith('/v1') || host.endsWith('/v1/')) {
      return `${host.replace(/\/+$/, '')}/responses`
    }
    // Standard: add /v1/responses
    return `${host}/v1/responses`
  }

  /**
   * Build request headers
   */
  private getHeaders(): Record<string, string> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }

    if (this.provider.apiKey) {
      headers['Authorization'] = `Bearer ${this.provider.apiKey}`
    }

    // OpenRouter requires extra headers
    if (this.provider.type === 'openrouter') {
      headers['HTTP-Referer'] = globalThis.location?.origin || 'https://paperagent.app'
      headers['X-Title'] = 'PaperAgent'
    }

    // Add custom headers
    if (this.provider.customHeaders) {
      Object.assign(headers, this.provider.customHeaders)
    }

    return headers
  }

  /**
   * Execute non-streaming request
   */
  protected async executeCore(request: AiRequest): Promise<AiResponse> {
    const responsesRequest: OpenAIResponsesRequest = {
      model: this.model.id,
      input: this.convertMessages(request.messages),
      temperature: request.temperature,
      max_output_tokens: request.maxTokens,
      stream: false,
    }

    if (request.tools?.length) {
      responsesRequest.tools = this.convertTools(request.tools)
    }

    if (this.provider.serviceTier) {
      responsesRequest.service_tier = this.provider.serviceTier
    }

    // Apply reasoning effort for o1/o3/gpt-5+ models
    if (request.thinking?.enabled && request.thinking.effort !== 'off') {
      const reasoningEffort = this.mapReasoningEffort(request.thinking.effort)
      if (reasoningEffort) {
        responsesRequest.reasoning = { effort: reasoningEffort }
        // o1/o3 models don't support temperature when using reasoning
        delete responsesRequest.temperature

        if (import.meta.env.DEV) {
          console.log('[OpenAI Responses] reasoning params:', { effort: reasoningEffort })
        }
      }
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(responsesRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.error?.message || `API error: ${response.status}`)
    }

    const data: OpenAIResponsesResponse = await response.json()

    // Extract text content from response
    let content = ''
    const output = data.output?.[0]
    if (output?.type === 'message' && output.content) {
      content = output.content
        .filter((c) => c.type === 'output_text')
        .map((c) => c.text)
        .join('')
    }

    return {
      id: data.id,
      model: this.model.id,
      content,
      blocks: content
        ? [
            {
              id: crypto.randomUUID(),
              type: MessageBlockType.TEXT,
              content,
              status: 'complete' as const,
              createdAt: Date.now(),
            },
          ]
        : [],
      usage: data.usage
        ? {
            promptTokens: data.usage.input_tokens,
            completionTokens: data.usage.output_tokens,
            totalTokens: data.usage.total_tokens,
          }
        : undefined,
      finishReason: data.status === 'completed' ? 'stop' : undefined,
    }
  }

  /**
   * Execute streaming request
   */
  protected async streamCore(
    request: AiRequest,
    onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    const responsesRequest: OpenAIResponsesRequest = {
      model: this.model.id,
      input: this.convertMessages(request.messages),
      temperature: request.temperature,
      max_output_tokens: request.maxTokens,
      stream: true,
    }

    if (request.tools?.length) {
      responsesRequest.tools = this.convertTools(request.tools)
    }

    if (this.provider.serviceTier) {
      responsesRequest.service_tier = this.provider.serviceTier
    }

    // Apply reasoning effort for o1/o3/gpt-5+ models
    if (request.thinking?.enabled && request.thinking.effort !== 'off') {
      const reasoningEffort = this.mapReasoningEffort(request.thinking.effort)
      if (reasoningEffort) {
        responsesRequest.reasoning = { effort: reasoningEffort }
        // o1/o3 models don't support temperature when using reasoning
        delete responsesRequest.temperature

        if (import.meta.env.DEV) {
          console.log('[OpenAI Responses] streaming reasoning params:', { effort: reasoningEffort })
        }
      }
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(responsesRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.error?.message || `API error: ${response.status}`)
    }

    const reader = response.body?.getReader()
    if (!reader) {
      throw new Error('Response body is not readable')
    }

    const decoder = new TextDecoder()
    let buffer = ''
    let fullContent = ''
    let responseId = ''
    let usage: AiResponse['usage'] | undefined

    // Tool call accumulation
    const toolCalls: ToolCall[] = []

    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })

        // Split by double newline (SSE event separator)
        const parts = buffer.split('\n\n')
        buffer = parts.pop() || ''

        for (const part of parts) {
          if (!part.trim()) continue

          // Parse SSE event - Responses API uses "event:" and "data:" lines
          const lines = part.split('\n')
          let eventType = ''
          let eventData = ''

          for (const line of lines) {
            if (line.startsWith('event:')) {
              eventType = line.slice(6).trim()
            } else if (line.startsWith('data:')) {
              eventData = line.slice(5).trim()
            }
          }

          if (!eventData) continue

          try {
            const event: ResponsesStreamEvent = JSON.parse(eventData)

            // Handle different event types
            switch (event.type || eventType) {
              case 'response.created':
                if (event.response) {
                  responseId = event.response.id
                }
                break

              case 'response.reasoning_summary_text.delta':
                // Reasoning/thinking content delta (o1/o3/gpt-5+ models)
                if (event.delta) {
                  onChunk({ type: 'thinking', content: event.delta })
                }
                break

              case 'response.reasoning_summary_part.added':
                // New reasoning part started - can be used for formatting
                break

              case 'response.output_text.delta':
                // Text content delta
                if (event.delta) {
                  fullContent += event.delta
                  onChunk({ type: 'text', content: event.delta })
                }
                break

              case 'response.function_call_arguments.done':
                // Tool call completed - parse and emit
                // The full tool call info would be in event.item
                break

              case 'response.completed':
                // Final response with usage
                if (event.response?.usage) {
                  usage = {
                    promptTokens: event.response.usage.input_tokens,
                    completionTokens: event.response.usage.output_tokens,
                    totalTokens: event.response.usage.total_tokens,
                  }
                }
                break

              // Other events we can ignore for basic text streaming
              case 'response.in_progress':
              case 'response.output_item.added':
              case 'response.content_part.added':
              case 'response.output_text.done':
              case 'response.content_part.done':
              case 'response.output_item.done':
                break

              default:
                // Log unknown events in dev mode
                if (import.meta.env.DEV) {
                  console.debug('[OpenAI Responses] Unknown event:', event.type || eventType)
                }
            }
          } catch {
            // Skip malformed JSON
          }
        }
      }
    } finally {
      reader.releaseLock()
    }

    // Send done chunk
    onChunk({ type: 'done', done: true, usage })

    return {
      id: responseId,
      model: this.model.id,
      content: fullContent,
      blocks: fullContent
        ? [
            {
              id: crypto.randomUUID(),
              type: MessageBlockType.TEXT,
              content: fullContent,
              status: 'complete' as const,
              createdAt: Date.now(),
            },
          ]
        : [],
      toolCalls: toolCalls.length > 0 ? toolCalls : undefined,
      usage,
      finishReason: 'stop',
    }
  }
}

// ==================== Factory Function ====================

export function createOpenAIResponsesAdapter(
  provider: Provider,
  model: Model
): OpenAIResponsesAdapter {
  return new OpenAIResponsesAdapter(provider, model)
}
