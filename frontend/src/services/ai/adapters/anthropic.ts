/**
 * Anthropic Claude Provider Adapter
 */

import type { Provider, Model } from '@/types/provider'
import type { Tool } from '@/types/tool'
import {
  AiExecutor,
  type AiRequest,
  type AiResponse,
  type AiMessage,
  type StreamChunk,
} from '../executor'

// ==================== Anthropic Types ====================

interface AnthropicMessage {
  role: 'user' | 'assistant'
  content: string | AnthropicContentBlock[]
}

interface AnthropicContentBlock {
  type: 'text' | 'image' | 'tool_use' | 'tool_result'
  text?: string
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
      input_schema: tool.inputSchema as Record<string, unknown>,
    }))
  }

  /**
   * Build API URL — uses anthropicApiHost if available (dual endpoint)
   */
  private getApiUrl(): string {
    let host = this.provider.anthropicApiHost || this.provider.apiHost
    if (host.endsWith('/')) {
      host = host.slice(0, -1)
    }
    return `${host}/v1/messages`
  }

  /**
   * Build request headers
   */
  private getHeaders(): Record<string, string> {
    return {
      'Content-Type': 'application/json',
      'x-api-key': this.provider.apiKey,
      'anthropic-version': '2023-06-01',
      ...(this.provider.customHeaders || {}),
    }
  }

  /**
   * Execute non-streaming request
   */
  protected async executeCore(request: AiRequest): Promise<AiResponse> {
    const { system, messages } = this.convertMessages(request.messages)

    const anthropicRequest: AnthropicRequest = {
      model: this.model.id,
      messages,
      system,
      max_tokens: request.maxTokens || 4096,
      temperature: request.temperature,
      stream: false,
    }

    if (request.tools?.length) {
      anthropicRequest.tools = this.convertTools(request.tools)
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(anthropicRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.error?.message || `API error: ${response.status}`)
    }

    const data: AnthropicResponse = await response.json()

    // Extract text content
    const textContent = data.content
      .filter(b => b.type === 'text')
      .map(b => b.text)
      .join('')

    // Extract tool calls
    const toolCalls = data.content
      .filter(b => b.type === 'tool_use')
      .map(b => ({
        id: b.id!,
        toolId: b.name!,
        toolName: b.name!,
        toolType: 'builtin' as const,
        arguments: b.input || {},
        status: 'pending' as const,
        createdAt: Date.now(),
        updatedAt: Date.now(),
      }))

    return {
      id: data.id,
      model: data.model,
      content: textContent,
      blocks: textContent
        ? [{
            id: crypto.randomUUID(),
            type: 'text' as const,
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

    const anthropicRequest: AnthropicRequest = {
      model: this.model.id,
      messages,
      system,
      max_tokens: request.maxTokens || 4096,
      temperature: request.temperature,
      stream: true,
    }

    if (request.tools?.length) {
      anthropicRequest.tools = this.convertTools(request.tools)
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(anthropicRequest),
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
    let responseModel = ''
    let finishReason = 'stop'
    let usage: AiResponse['usage'] | undefined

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
                if (event.content_block?.type === 'tool_use' && event.index !== undefined) {
                  currentToolIndex = event.index
                  toolCallsMap.set(event.index, {
                    id: event.content_block.id || '',
                    name: event.content_block.name || '',
                    input: '',
                  })
                }
                break

              case 'content_block_delta':
                if (event.delta?.type === 'text_delta' && event.delta.text) {
                  fullContent += event.delta.text
                  onChunk({ type: 'text', content: event.delta.text })
                }
                if (event.delta?.type === 'input_json_delta' && event.delta.partial_json) {
                  const tc = toolCallsMap.get(currentToolIndex)
                  if (tc) {
                    tc.input += event.delta.partial_json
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
        } catch {}

        onChunk({
          type: 'tool_call',
          toolCall: {
            id: tc.id,
            toolId: tc.name,
            toolName: tc.name,
            arguments: args,
            status: 'pending',
          },
        })

        return {
          id: tc.id,
          toolId: tc.name,
          toolName: tc.name,
          toolType: 'builtin' as const,
          arguments: args,
          status: 'pending' as const,
          createdAt: Date.now(),
          updatedAt: Date.now(),
        }
      })

    if (toolCalls.length > 0) {
      finishReason = 'tool_calls'
    }

    // Send done chunk
    onChunk({ type: 'done', done: true, usage })

    return {
      id: responseId,
      model: responseModel,
      content: fullContent,
      blocks: fullContent
        ? [{
            id: crypto.randomUUID(),
            type: 'text' as const,
            content: fullContent,
            status: 'complete' as const,
            createdAt: Date.now(),
          }]
        : [],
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
