/**
 * OpenAI-compatible Provider Adapter
 * Handles OpenAI, DeepSeek, SiliconFlow, Qwen, Doubao, and other OpenAI-compatible APIs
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
import { getOpenAIReasoningParams } from '../reasoning'

// ==================== OpenAI Types ====================

interface OpenAIMessage {
  role: 'system' | 'user' | 'assistant' | 'tool'
  content: string | null
  tool_calls?: OpenAIToolCall[]
  tool_call_id?: string
}

interface OpenAIToolCall {
  id: string
  type: 'function'
  function: {
    name: string
    arguments: string
  }
}

interface OpenAITool {
  type: 'function'
  function: {
    name: string
    description: string
    parameters: Record<string, unknown>
  }
}

interface OpenAIRequest {
  model: string
  messages: OpenAIMessage[]
  tools?: OpenAITool[]
  tool_choice?: 'auto' | 'none' | { type: 'function'; function: { name: string } }
  temperature?: number
  max_tokens?: number
  stream?: boolean
  stream_options?: { include_usage: boolean }
  service_tier?: string
  // Reasoning/thinking parameters - varies by provider
  reasoning_effort?: string
  reasoning?: { effort?: string; enabled?: boolean }
  enable_thinking?: boolean
  thinking_budget?: number
  thinking?: { type?: string }
  reasoningEffort?: string
  extra_body?: Record<string, unknown>
  // Allow additional dynamic parameters
  [key: string]: unknown
}

interface OpenAIResponse {
  id: string
  object: string
  created: number
  model: string
  choices: Array<{
    index: number
    message: {
      role: string
      content: string | null
      tool_calls?: OpenAIToolCall[]
    }
    finish_reason: string
  }>
  usage?: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  }
}

interface OpenAIStreamChunk {
  id: string
  object: string
  created: number
  model: string
  choices: Array<{
    index: number
    delta: {
      role?: string
      content?: string | null
      // Reasoning/thinking content (DeepSeek, OpenRouter, etc.)
      reasoning_content?: string | null
      reasoning?: string | null
      tool_calls?: Array<{
        index: number
        id?: string
        type?: string
        function?: {
          name?: string
          arguments?: string
        }
      }>
    }
    finish_reason: string | null
  }>
  usage?: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  }
}

// ==================== Adapter Class ====================

export class OpenAIAdapter extends AiExecutor {
  constructor(
    private provider: Provider,
    private model: Model
  ) {
    super()
  }

  /**
   * Get reasoning/thinking parameters for the current provider + model
   * Delegates to the shared reasoning helper which handles all provider formats
   */
  private getReasoningParams(request: AiRequest): Record<string, unknown> {
    if (!request.thinking?.enabled || request.thinking.effort === 'off') {
      return {}
    }

    return getOpenAIReasoningParams(
      this.model,
      this.provider,
      request.thinking.effort,
      request.maxTokens
    )
  }

  /**
   * Convert internal messages to OpenAI format
   */
  private convertMessages(messages: AiMessage[]): OpenAIMessage[] {
    return messages.map((msg) => {
      if (typeof msg.content === 'string') {
        return {
          role: msg.role as OpenAIMessage['role'],
          content: msg.content,
        }
      }

      // Handle content blocks
      const textContent = msg.content
        .filter((b) => b.type === 'text')
        .map((b) => b.text)
        .join('\n')

      return {
        role: msg.role as OpenAIMessage['role'],
        content: textContent || null,
      }
    })
  }

  /**
   * Convert tools to OpenAI format
   */
  private convertTools(tools: Tool[]): OpenAITool[] {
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
   * Build API URL
   */
  private getApiUrl(): string {
    let host = this.provider.apiHost
    if (host.endsWith('/')) {
      host = host.slice(0, -1)
    }
    // Handle Ollama special case
    if (this.provider.type === 'ollama') {
      return `${host}/v1/chat/completions`
    }
    // Standard OpenAI-compatible endpoint
    // If host already ends with /v1, don't add it again
    if (host.endsWith('/v1') || host.endsWith('/v1/')) {
      return `${host.replace(/\/+$/, '')}/chat/completions`
    }
    // Check if host already contains a full path (e.g., OpenRouter or other APIs)
    if (host.includes('/chat/completions')) {
      return host
    }
    return `${host}/v1/chat/completions`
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
    const openaiRequest: OpenAIRequest = {
      model: this.model.id,
      messages: this.convertMessages(request.messages),
      temperature: request.temperature,
      max_tokens: request.maxTokens,
      stream: false,
    }

    if (request.tools?.length) {
      openaiRequest.tools = this.convertTools(request.tools)
      openaiRequest.tool_choice = 'auto'
    }

    // Apply service tier if supported
    if (this.provider.serviceTier) {
      openaiRequest.service_tier = this.provider.serviceTier
    }

    // Apply thinking/reasoning parameters (handles all providers: OpenAI, DeepSeek, Qwen, etc.)
    const reasoningParams = this.getReasoningParams(request)
    if (Object.keys(reasoningParams).length > 0) {
      Object.assign(openaiRequest, reasoningParams)
      // Most reasoning models don't support temperature
      if ('temperature' in reasoningParams) {
        delete openaiRequest.temperature
      }

      if (import.meta.env.DEV) {
        console.log('[OpenAI] reasoning params:', reasoningParams)
      }
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(openaiRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.error?.message || `API error: ${response.status}`)
    }

    const data: OpenAIResponse = await response.json()
    const choice = data.choices[0]

    return {
      id: data.id,
      model: data.model,
      content: choice.message.content || '',
      blocks: choice.message.content
        ? [
          {
            id: crypto.randomUUID(),
            type: MessageBlockType.TEXT,
            content: choice.message.content,
            status: 'complete' as const,
            createdAt: Date.now(),
          },
        ]
        : [],
      toolCalls: choice.message.tool_calls?.map((tc) => ({
        id: tc.id,
        name: tc.function.name,
        type: 'builtin' as const,
        arguments: JSON.parse(tc.function.arguments),
        status: 'pending' as const,
        createdAt: Date.now(),
      })),
      usage: data.usage
        ? {
          promptTokens: data.usage.prompt_tokens,
          completionTokens: data.usage.completion_tokens,
          totalTokens: data.usage.total_tokens,
        }
        : undefined,
      finishReason: choice.finish_reason as AiResponse['finishReason'],
    }
  }

  /**
   * Execute streaming request
   */
  protected async streamCore(
    request: AiRequest,
    onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    const openaiRequest: OpenAIRequest = {
      model: this.model.id,
      messages: this.convertMessages(request.messages),
      temperature: request.temperature,
      max_tokens: request.maxTokens,
      stream: true,
    }

    // Request usage stats in stream if provider supports it
    if (!this.provider.apiOptions?.isNotSupportStreamOptions) {
      openaiRequest.stream_options = { include_usage: true }
    }

    if (request.tools?.length) {
      openaiRequest.tools = this.convertTools(request.tools)
      openaiRequest.tool_choice = 'auto'
    }

    // Apply service tier if supported
    if (this.provider.serviceTier) {
      openaiRequest.service_tier = this.provider.serviceTier
    }

    // Apply thinking/reasoning parameters (handles all providers: OpenAI, DeepSeek, Qwen, etc.)
    const reasoningParams = this.getReasoningParams(request)
    if (Object.keys(reasoningParams).length > 0) {
      Object.assign(openaiRequest, reasoningParams)
      if ('temperature' in reasoningParams) {
        delete openaiRequest.temperature
      }

      if (import.meta.env.DEV) {
        console.log('[OpenAI] streaming reasoning params:', reasoningParams)
      }
    }

    const response = await fetch(this.getApiUrl(), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(openaiRequest),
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
    let finishReason: string | null = null
    let usage: AiResponse['usage'] | undefined

    // Tool call accumulation
    const toolCallsMap = new Map<
      number,
      { id: string; name: string; arguments: string }
    >()

    // Track thinking/reasoning content
    let thinkingContent = ''
    let thinkingStartTime: number | null = null
    let thinkingEmitted = false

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
          if (data === '[DONE]') continue
          if (!data) continue

          try {
            const chunk: OpenAIStreamChunk = JSON.parse(data)
            responseId = chunk.id
            responseModel = chunk.model

            const choice = chunk.choices[0]
            if (!choice) continue

            // Handle reasoning/thinking content (DeepSeek, OpenRouter, Qwen, etc.)
            const reasoningText = choice.delta.reasoning_content || choice.delta.reasoning
            if (reasoningText) {
              // Emit thinking_start on first thinking chunk
              if (!thinkingEmitted) {
                thinkingEmitted = true
                thinkingStartTime = Date.now()
                onChunk({ type: 'thinking', content: '', thinkingStatus: 'start' })
              }
              thinkingContent += reasoningText
              const elapsedMs = thinkingStartTime ? Date.now() - thinkingStartTime : 0
              onChunk({ type: 'thinking', content: reasoningText, thinkingMillsec: elapsedMs, thinkingStatus: 'streaming' })
            }

            // Handle content delta
            if (choice.delta.content) {
              fullContent += choice.delta.content
              onChunk({ type: 'text', content: choice.delta.content })
            }

            // Handle tool calls
            if (choice.delta.tool_calls) {
              for (const tc of choice.delta.tool_calls) {
                const existing = toolCallsMap.get(tc.index) || {
                  id: '',
                  name: '',
                  arguments: '',
                }
                if (tc.id) existing.id = tc.id
                if (tc.function?.name) existing.name = tc.function.name
                if (tc.function?.arguments)
                  existing.arguments += tc.function.arguments
                toolCallsMap.set(tc.index, existing)
              }
            }

            // Handle finish reason
            if (choice.finish_reason) {
              finishReason = choice.finish_reason
              // Emit thinking_complete if we had thinking content
              if (thinkingEmitted && thinkingStartTime) {
                const totalMs = Date.now() - thinkingStartTime
                onChunk({ type: 'thinking', content: '', thinkingMillsec: totalMs, thinkingStatus: 'complete' })
              }
            }

            // Handle usage (some providers send it in stream)
            if (chunk.usage) {
              usage = {
                promptTokens: chunk.usage.prompt_tokens,
                completionTokens: chunk.usage.completion_tokens,
                totalTokens: chunk.usage.total_tokens,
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

    // Convert accumulated tool calls
    const toolCalls = Array.from(toolCallsMap.values())
      .filter((tc) => tc.id && tc.name)
      .map((tc) => {
        onChunk({
          type: 'tool_call',
          toolCall: {
            id: tc.id,
            name: tc.name,
            arguments: JSON.parse(tc.arguments || '{}'),
            status: 'pending',
          },
        })
        return {
          id: tc.id,
          name: tc.name,
          type: 'builtin' as const,
          arguments: JSON.parse(tc.arguments || '{}'),
          status: 'pending' as const,
          createdAt: Date.now(),
        } satisfies ToolCall
      })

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

export function createOpenAIAdapter(
  provider: Provider,
  model: Model
): OpenAIAdapter {
  return new OpenAIAdapter(provider, model)
}
