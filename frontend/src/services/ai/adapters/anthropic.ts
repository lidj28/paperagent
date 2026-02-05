/**
 * Anthropic Claude Provider Adapter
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
} from '../executor'
import { getAnthropicReasoningParams } from '../reasoning'

// ==================== Anthropic Types ====================

interface AnthropicMessage {
  role: 'user' | 'assistant'
  content: string | AnthropicContentBlock[]
}

interface AnthropicContentBlock {
  type: 'text' | 'image' | 'tool_use' | 'tool_result' | 'thinking'
  text?: string
  thinking?: string
  source?: {
    type: 'base64'
    media_type: string
    data: string
  }
  id?: string
  name?: string
  input?: Record<string, unknown>
  tool_use_id?: string
  content?: string
  is_error?: boolean
}

interface AnthropicTool {
  name: string
  description: string
  input_schema: Record<string, unknown>
}

interface AnthropicRequest {
  model: string
  messages: AnthropicMessage[]
  system?: string
  tools?: AnthropicTool[]
  max_tokens: number
  temperature?: number
  stream?: boolean
  thinking?: {
    type: 'enabled' | 'disabled'
    budget_tokens?: number
  }
}

interface AnthropicResponse {
  id: string
  type: string
  role: string
  content: AnthropicContentBlock[]
  model: string
  stop_reason: string
  usage: {
    input_tokens: number
    output_tokens: number
  }
}

interface AnthropicStreamEvent {
  type: string
  index?: number
  content_block?: AnthropicContentBlock
  delta?: {
    type: string
    text?: string
    thinking?: string
    partial_json?: string
  }
  message?: AnthropicResponse
  usage?: {
    input_tokens?: number
    output_tokens?: number
  }
}

// ==================== Adapter Class ====================

export class AnthropicAdapter extends AiExecutor {
  constructor(
    private provider: Provider,
    private model: Model
  ) {
    super()
  }

  /**
   * Convert internal messages to Anthropic format
   */
  private convertMessages(messages: AiMessage[]): {
    system?: string
    messages: AnthropicMessage[]
  } {
    let system: string | undefined
    const anthropicMessages: AnthropicMessage[] = []

    for (const msg of messages) {
      if (msg.role === 'system') {
        system = typeof msg.content === 'string'
          ? msg.content
          : msg.content.filter(b => b.type === 'text').map(b => b.text).join('\n')
        continue
      }

      if (typeof msg.content === 'string') {
        anthropicMessages.push({
          role: msg.role as 'user' | 'assistant',
          content: msg.content,
        })
      } else {
        const blocks: AnthropicContentBlock[] = msg.content.map(block => {
          if (block.type === 'text') {
            return { type: 'text', text: block.text }
          }
          if (block.type === 'image' && block.imageUrl) {
            // Handle base64 images
            const match = block.imageUrl.match(/^data:(.+);base64,(.+)$/)
            if (match) {
              return {
                type: 'image',
                source: {
                  type: 'base64',
                  media_type: match[1],
                  data: match[2],
                },
              }
            }
          }
          if (block.type === 'tool_use') {
            return {
              type: 'tool_use',
              id: block.toolUseId,
              name: block.toolName,
              input: block.toolInput,
            }
          }
          if (block.type === 'tool_result') {
            return {
              type: 'tool_result',
              tool_use_id: block.toolUseId,
              content: String(block.toolResult),
              is_error: block.isError,
            }
          }
          return { type: 'text', text: '' }
        })

        anthropicMessages.push({
          role: msg.role as 'user' | 'assistant',
          content: blocks,
        })
      }
    }

    return { system, messages: anthropicMessages }
  }

  /**
   * Convert tools to Anthropic format
   */
  private convertTools(tools: Tool[]): AnthropicTool[] {
    return tools.map(tool => ({
      name: tool.name,
      description: tool.description,
      input_schema: tool.inputSchema as unknown as Record<string, unknown>,
    }))
  }

  /**
   * Get thinking parameters using the shared reasoning helper
   */
  private getThinkingParams(request: AiRequest): {
    thinking?: { type: 'enabled' | 'disabled'; budget_tokens?: number }
    temperature?: undefined
    needsBetaHeader: boolean
  } {
    const thinkingRequested = request.thinking?.enabled && request.thinking.effort !== 'off'
    if (!thinkingRequested) {
      return { needsBetaHeader: false }
    }

    const params = getAnthropicReasoningParams(
      this.model,
      request.thinking?.effort,
      request.maxTokens
    )

    return {
      thinking: params.thinking,
      temperature: params.temperature,
      needsBetaHeader: params.needsBetaHeader || false,
    }
  }

  /**
   * Build API URL — uses anthropicApiHost if available (dual endpoint)
   * Normalizes URL to ensure proper path construction
   */
  private getApiUrl(): string {
    let host = this.provider.anthropicApiHost || this.provider.apiHost

    // Normalize URL: remove trailing slashes and /v1 suffix
    // This ensures we don't get /v1/v1/messages if user configured apiHost with /v1
    host = host.trim()
    if (host.endsWith('/')) {
      host = host.slice(0, -1)
    }
    // Remove /v1 suffix if present (we'll add our own path)
    if (host.endsWith('/v1')) {
      host = host.slice(0, -3)
    }

    const url = `${host}/v1/messages`

    // Debug logging in development
    if (import.meta.env.DEV) {
      console.log('[Anthropic] API URL:', url, '(from host:', this.provider.apiHost, ')')
    }

    return url
  }

  /**
   * Build request headers
   * @param enableThinking - Whether extended thinking is enabled for this request
   */
  private getHeaders(enableThinking = false): Record<string, string> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      'x-api-key': this.provider.apiKey,
      'anthropic-version': '2023-06-01',
      // Required for direct browser access
      'anthropic-dangerous-direct-browser-access': 'true',
    }

    // Extended thinking requires the beta header
    if (enableThinking) {
      headers['anthropic-beta'] = 'extended-thinking-2025-04-14'
    }

    // Merge custom headers last so they can override defaults
    if (this.provider.customHeaders) {
      Object.assign(headers, this.provider.customHeaders)
    }

    return headers
  }

  /**
   * Parse error response from Anthropic API
   */
  private async parseError(response: Response): Promise<Error> {
    const requestId = response.headers.get('request-id') || 'unknown'
    let errorMessage = `Anthropic API error: ${response.status}`

    try {
      const errorBody = await response.json()
      if (errorBody.error?.message) {
        errorMessage = `${errorBody.error.message} (status: ${response.status}, request-id: ${requestId})`
      }
    } catch {
      // If JSON parsing fails, use status text
      errorMessage = `Anthropic API error: ${response.status} ${response.statusText} (request-id: ${requestId})`
    }

    if (import.meta.env.DEV) {
      console.error('[Anthropic] API Error:', {
        status: response.status,
        requestId,
        url: this.getApiUrl(),
        model: this.model.id,
      })
    }

    return new Error(errorMessage)
  }

  /**
   * Execute non-streaming request
   */
  protected async executeCore(request: AiRequest): Promise<AiResponse> {
    const { system, messages } = this.convertMessages(request.messages)

    const thinkingParams = this.getThinkingParams(request)
    const thinkingEnabled = !!thinkingParams.thinking
    const budgetTokens = thinkingParams.thinking?.budget_tokens || 0

    const anthropicRequest: AnthropicRequest = {
      model: this.model.id,
      messages,
      system,
      max_tokens: thinkingEnabled
        ? Math.max(request.maxTokens || 16000, budgetTokens + 4096)
        : (request.maxTokens || 4096),
      temperature: thinkingEnabled ? undefined : request.temperature,
      stream: false,
    }

    if (thinkingEnabled) {
      anthropicRequest.thinking = thinkingParams.thinking
    }

    if (request.tools?.length) {
      anthropicRequest.tools = this.convertTools(request.tools)
    }

    if (import.meta.env.DEV) {
      console.log('[Anthropic] executeCore request:', {
        model: anthropicRequest.model,
        thinking: anthropicRequest.thinking,
        max_tokens: anthropicRequest.max_tokens,
      })
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(thinkingParams.needsBetaHeader),
      body: JSON.stringify(anthropicRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      throw await this.parseError(response)
    }

    const data: AnthropicResponse = await response.json()

    // Extract text content
    const textContent = data.content
      .filter(b => b.type === 'text')
      .map(b => b.text)
      .join('')

    // Extract tool calls
    const toolCalls: ToolCall[] = data.content
      .filter(b => b.type === 'tool_use')
      .map(b => ({
        id: b.id!,
        name: b.name!,
        type: 'builtin' as const,
        arguments: (b.input || {}) as Record<string, unknown>,
        status: 'pending' as const,
        createdAt: Date.now(),
      }))

    return {
      id: data.id,
      model: data.model,
      content: textContent,
      blocks: textContent
        ? [{
          id: crypto.randomUUID(),
          type: MessageBlockType.TEXT,
          content: textContent,
          status: 'complete' as const,
          createdAt: Date.now(),
        }]
        : [],
      toolCalls: toolCalls.length > 0 ? toolCalls : undefined,
      usage: {
        promptTokens: data.usage.input_tokens,
        completionTokens: data.usage.output_tokens,
        totalTokens: data.usage.input_tokens + data.usage.output_tokens,
      },
      finishReason: data.stop_reason === 'tool_use' ? 'tool_calls' : 'stop',
    }
  }

  /**
   * Execute streaming request
   */
  protected async streamCore(
    request: AiRequest,
    onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    const { system, messages } = this.convertMessages(request.messages)

    const thinkingParams = this.getThinkingParams(request)
    const thinkingEnabled = !!thinkingParams.thinking
    const budgetTokens = thinkingParams.thinking?.budget_tokens || 0

    const anthropicRequest: AnthropicRequest = {
      model: this.model.id,
      messages,
      system,
      max_tokens: thinkingEnabled
        ? Math.max(request.maxTokens || 16000, budgetTokens + 4096)
        : (request.maxTokens || 4096),
      temperature: thinkingEnabled ? undefined : request.temperature,
      stream: true,
    }

    if (thinkingEnabled) {
      anthropicRequest.thinking = thinkingParams.thinking
    }

    if (request.tools?.length) {
      anthropicRequest.tools = this.convertTools(request.tools)
    }

    if (import.meta.env.DEV) {
      console.log('[Anthropic] streamCore request:', {
        model: anthropicRequest.model,
        thinking: anthropicRequest.thinking,
        max_tokens: anthropicRequest.max_tokens,
        url: this.getApiUrl(),
      })
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(thinkingParams.needsBetaHeader),
      body: JSON.stringify(anthropicRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      throw await this.parseError(response)
    }

    const reader = response.body?.getReader()
    if (!reader) {
      throw new Error('Response body is not readable')
    }

    const decoder = new TextDecoder()
    let buffer = ''
    let fullContent = ''
    let thinkingContent = ''
    let responseId = ''
    let responseModel = ''
    let finishReason = 'stop'
    let usage: AiResponse['usage'] | undefined
    let isInThinkingBlock = false
    let thinkingStartTime: number | null = null

    // Tool call accumulation
    const toolCallsMap = new Map<number, { id: string; name: string; input: string }>()
    let currentToolIndex = -1

    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const data = line.slice(6).trim()
          if (!data) continue

          try {
            const event: AnthropicStreamEvent = JSON.parse(data)

            switch (event.type) {
              case 'message_start':
                if (event.message) {
                  responseId = event.message.id
                  responseModel = event.message.model
                }
                if (event.usage?.input_tokens) {
                  usage = {
                    promptTokens: event.usage.input_tokens,
                    completionTokens: 0,
                    totalTokens: event.usage.input_tokens,
                  }
                }
                break

              case 'content_block_start':
                if (event.content_block?.type === 'thinking') {
                  isInThinkingBlock = true
                  thinkingStartTime = Date.now()
                  onChunk({ type: 'thinking', content: '', thinkingStatus: 'start' })
                } else if (event.content_block?.type === 'tool_use' && event.index !== undefined) {
                  currentToolIndex = event.index
                  toolCallsMap.set(event.index, {
                    id: event.content_block.id || '',
                    name: event.content_block.name || '',
                    input: '',
                  })
                }
                break

              case 'content_block_delta':
                if (event.delta?.type === 'thinking_delta' && event.delta.thinking) {
                  thinkingContent += event.delta.thinking
                  const elapsedMs = thinkingStartTime ? Date.now() - thinkingStartTime : 0
                  onChunk({ type: 'thinking', content: event.delta.thinking, thinkingMillsec: elapsedMs, thinkingStatus: 'streaming' })
                } else if (event.delta?.type === 'text_delta' && event.delta.text) {
                  fullContent += event.delta.text
                  onChunk({ type: 'text', content: event.delta.text })
                } else if (event.delta?.type === 'input_json_delta' && event.delta.partial_json) {
                  const tc = toolCallsMap.get(currentToolIndex)
                  if (tc) {
                    tc.input += event.delta.partial_json
                  }
                }
                break

              case 'content_block_stop':
                if (isInThinkingBlock) {
                  isInThinkingBlock = false
                  // Emit thinking complete with final time
                  if (thinkingStartTime) {
                    const totalMs = Date.now() - thinkingStartTime
                    onChunk({ type: 'thinking', content: '', thinkingMillsec: totalMs, thinkingStatus: 'complete' })
                  }
                }
                break

              case 'message_delta':
                if (event.usage?.output_tokens && usage) {
                  usage.completionTokens = event.usage.output_tokens
                  usage.totalTokens = usage.promptTokens + event.usage.output_tokens
                }
                break

              case 'message_stop':
                // Message complete
                break
            }
          } catch {
            // Skip malformed JSON
          }
        }
      }
    } finally {
      reader.releaseLock()
    }

    // Convert accumulated tool calls
    const toolCalls = Array.from(toolCallsMap.values())
      .filter(tc => tc.id && tc.name)
      .map(tc => {
        let args = {}
        try {
          args = JSON.parse(tc.input || '{}')
        } catch { }

        onChunk({
          type: 'tool_call',
          toolCall: {
            id: tc.id,
            name: tc.name,
            arguments: args,
            status: 'pending',
          },
        })

        return {
          id: tc.id,
          name: tc.name,
          type: 'builtin' as const,
          arguments: args as Record<string, unknown>,
          status: 'pending' as const,
          createdAt: Date.now(),
        } satisfies ToolCall
      })

    if (toolCalls.length > 0) {
      finishReason = 'tool_calls'
    }

    // Send done chunk
    onChunk({ type: 'done', done: true, usage })

    // Build blocks array with thinking + text
    const blocks: AiResponse['blocks'] = []

    if (thinkingContent) {
      blocks.push({
        id: crypto.randomUUID(),
        type: MessageBlockType.THINKING,
        content: thinkingContent,
        status: 'complete' as const,
        createdAt: Date.now(),
        duration: thinkingStartTime ? Date.now() - thinkingStartTime : undefined,
      })
    }

    if (fullContent) {
      blocks.push({
        id: crypto.randomUUID(),
        type: MessageBlockType.TEXT,
        content: fullContent,
        status: 'complete' as const,
        createdAt: Date.now(),
      })
    }

    return {
      id: responseId,
      model: responseModel,
      content: fullContent,
      blocks,
      toolCalls: toolCalls.length > 0 ? toolCalls : undefined,
      usage,
      finishReason: finishReason as AiResponse['finishReason'],
    }
  }
}

// ==================== Factory Function ====================

export function createAnthropicAdapter(provider: Provider, model: Model): AnthropicAdapter {
  return new AnthropicAdapter(provider, model)
}
