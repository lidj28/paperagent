/**
 * Google Gemini Provider Adapter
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

// ==================== Gemini Types ====================

interface GeminiContent {
  role: 'user' | 'model'
  parts: GeminiPart[]
}

type GeminiPart =
  | { text: string }
  | { inlineData: { mimeType: string; data: string } }
  | { functionCall: { name: string; args: Record<string, unknown> } }
  | { functionResponse: { name: string; response: { content: unknown } } }

interface GeminiTool {
  functionDeclarations: Array<{
    name: string
    description: string
    parameters: Record<string, unknown>
  }>
}

interface GeminiRequest {
  contents: GeminiContent[]
  systemInstruction?: { parts: Array<{ text: string }> }
  tools?: GeminiTool[]
  generationConfig?: {
    temperature?: number
    maxOutputTokens?: number
    topP?: number
    topK?: number
  }
}

interface GeminiResponse {
  candidates: Array<{
    content: {
      role: string
      parts: GeminiPart[]
    }
    finishReason: string
  }>
  usageMetadata?: {
    promptTokenCount: number
    candidatesTokenCount: number
    totalTokenCount: number
  }
}

interface GeminiStreamChunk {
  candidates?: Array<{
    content?: {
      role?: string
      parts?: GeminiPart[]
    }
    finishReason?: string
    // Thinking content from Gemini thinking models
    groundingMetadata?: {
      thoughtProcess?: string
    }
  }>
  // Thinking content (alternative location in some API versions)
  modelIntermediateResponses?: Array<{
    content?: {
      parts?: Array<{ thought?: string; text?: string }>
    }
  }>
  usageMetadata?: {
    promptTokenCount: number
    candidatesTokenCount: number
    totalTokenCount: number
    thoughtsTokenCount?: number
  }
}

// ==================== Adapter Class ====================

export class GeminiAdapter extends AiExecutor {
  constructor(
    private provider: Provider,
    private model: Model
  ) {
    super()
  }

  /**
   * Convert internal messages to Gemini format
   */
  private convertMessages(messages: AiMessage[]): {
    systemInstruction?: { parts: Array<{ text: string }> }
    contents: GeminiContent[]
  } {
    let systemInstruction: { parts: Array<{ text: string }> } | undefined
    const contents: GeminiContent[] = []

    for (const msg of messages) {
      if (msg.role === 'system') {
        const text = typeof msg.content === 'string'
          ? msg.content
          : msg.content.filter(b => b.type === 'text').map(b => b.text).join('\n')
        systemInstruction = { parts: [{ text }] }
        continue
      }

      const role = msg.role === 'assistant' ? 'model' : 'user'

      if (typeof msg.content === 'string') {
        contents.push({
          role,
          parts: [{ text: msg.content }],
        })
      } else {
        const parts: GeminiPart[] = []

        for (const block of msg.content) {
          if (block.type === 'text' && block.text) {
            parts.push({ text: block.text })
          }
          if (block.type === 'image' && block.imageUrl) {
            // Handle base64 images
            const match = block.imageUrl.match(/^data:(.+);base64,(.+)$/)
            if (match) {
              parts.push({
                inlineData: {
                  mimeType: match[1],
                  data: match[2],
                },
              })
            }
          }
          if (block.type === 'tool_use' && block.toolName) {
            parts.push({
              functionCall: {
                name: block.toolName,
                args: block.toolInput || {},
              },
            })
          }
          if (block.type === 'tool_result') {
            parts.push({
              functionResponse: {
                name: block.toolName || '',
                response: { content: block.toolResult },
              },
            })
          }
        }

        if (parts.length > 0) {
          contents.push({ role, parts })
        }
      }
    }

    return { systemInstruction, contents }
  }

  /**
   * Convert tools to Gemini format
   */
  private convertTools(tools: Tool[]): GeminiTool[] {
    return [{
      functionDeclarations: tools.map(tool => ({
        name: tool.name,
        description: tool.description,
        parameters: tool.inputSchema as unknown as Record<string, unknown>,
      })),
    }]
  }

  /**
   * Build API URL
   */
  private getApiUrl(stream = false): string {
    let host = this.provider.apiHost
    if (host.endsWith('/')) {
      host = host.slice(0, -1)
    }
    const action = stream ? 'streamGenerateContent' : 'generateContent'
    return `${host}/models/${this.model.id}:${action}?key=${this.provider.apiKey}`
  }

  /**
   * Build request headers
   */
  private getHeaders(): Record<string, string> {
    return {
      'Content-Type': 'application/json',
      ...(this.provider.customHeaders || {}),
    }
  }

  /**
   * Execute non-streaming request
   */
  protected async executeCore(request: AiRequest): Promise<AiResponse> {
    const { systemInstruction, contents } = this.convertMessages(request.messages)

    const geminiRequest: GeminiRequest = {
      contents,
      systemInstruction,
      generationConfig: {
        temperature: request.temperature,
        maxOutputTokens: request.maxTokens,
      },
    }

    if (request.tools?.length) {
      geminiRequest.tools = this.convertTools(request.tools)
    }

    const response = await fetch(this.getApiUrl(false), {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(geminiRequest),
      signal: request.signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.error?.message || `API error: ${response.status}`)
    }

    const data: GeminiResponse = await response.json()
    const candidate = data.candidates[0]

    // Extract text content
    const textContent = candidate.content.parts
      .filter((p): p is { text: string } => 'text' in p)
      .map(p => p.text)
      .join('')

    // Extract function calls
    const functionCalls = candidate.content.parts
      .filter((p): p is { functionCall: { name: string; args: Record<string, unknown> } } =>
        'functionCall' in p
      )

    const toolCalls: ToolCall[] = functionCalls.map(fc => ({
      id: crypto.randomUUID(),
      name: fc.functionCall.name,
      type: 'builtin' as const,
      arguments: fc.functionCall.args,
      status: 'pending' as const,
      createdAt: Date.now(),
    }))

    return {
      id: crypto.randomUUID(),
      model: this.model.id,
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
      usage: data.usageMetadata
        ? {
          promptTokens: data.usageMetadata.promptTokenCount,
          completionTokens: data.usageMetadata.candidatesTokenCount,
          totalTokens: data.usageMetadata.totalTokenCount,
        }
        : undefined,
      finishReason: candidate.finishReason === 'STOP' ? 'stop'
        : functionCalls.length > 0 ? 'tool_calls'
          : 'stop',
    }
  }

  /**
   * Execute streaming request
   */
  protected async streamCore(
    request: AiRequest,
    onChunk: (chunk: StreamChunk) => void
  ): Promise<AiResponse> {
    const { systemInstruction, contents } = this.convertMessages(request.messages)

    const geminiRequest: GeminiRequest = {
      contents,
      systemInstruction,
      generationConfig: {
        temperature: request.temperature,
        maxOutputTokens: request.maxTokens,
      },
    }

    if (request.tools?.length) {
      geminiRequest.tools = this.convertTools(request.tools)
    }

    const response = await fetch(this.getApiUrl(true) + '&alt=sse', {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(geminiRequest),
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
    let thinkingContent = ''
    let thinkingStartTime: number | null = null
    let thinkingEmitted = false
    let finishReason: string | null = null
    let usage: AiResponse['usage'] | undefined
    const allFunctionCalls: Array<{ name: string; args: Record<string, unknown> }> = []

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
            const chunk: GeminiStreamChunk = JSON.parse(data)

            // Handle thinking content from Gemini thinking models
            const thoughtContent =
              chunk.candidates?.[0]?.groundingMetadata?.thoughtProcess ||
              chunk.modelIntermediateResponses?.[0]?.content?.parts?.[0]?.thought

            if (thoughtContent) {
              // Emit thinking_start on first thinking chunk
              if (!thinkingEmitted) {
                thinkingEmitted = true
                thinkingStartTime = Date.now()
                onChunk({ type: 'thinking', content: '', thinkingStatus: 'start' })
              }
              thinkingContent += thoughtContent
              const elapsedMs = thinkingStartTime ? Date.now() - thinkingStartTime : 0
              onChunk({ type: 'thinking', content: thoughtContent, thinkingMillsec: elapsedMs, thinkingStatus: 'streaming' })
            }

            if (chunk.candidates?.[0]?.content?.parts) {
              for (const part of chunk.candidates[0].content.parts) {
                if ('text' in part) {
                  fullContent += part.text
                  onChunk({ type: 'text', content: part.text })
                }
                if ('functionCall' in part) {
                  allFunctionCalls.push({
                    name: part.functionCall.name,
                    args: part.functionCall.args,
                  })
                }
              }
            }

            if (chunk.candidates?.[0]?.finishReason) {
              finishReason = chunk.candidates[0].finishReason
              // Emit thinking_complete if we had thinking content
              if (thinkingEmitted && thinkingStartTime) {
                const totalMs = Date.now() - thinkingStartTime
                onChunk({ type: 'thinking', content: '', thinkingMillsec: totalMs, thinkingStatus: 'complete' })
              }
            }

            if (chunk.usageMetadata) {
              usage = {
                promptTokens: chunk.usageMetadata.promptTokenCount,
                completionTokens: chunk.usageMetadata.candidatesTokenCount,
                totalTokens: chunk.usageMetadata.totalTokenCount,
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

    // Convert function calls to tool calls
    const toolCalls: ToolCall[] = allFunctionCalls.map(fc => {
      const toolCall = {
        id: crypto.randomUUID(),
        name: fc.name,
        type: 'builtin' as const,
        arguments: fc.args,
        status: 'pending' as const,
        createdAt: Date.now(),
      }

      onChunk({
        type: 'tool_call',
        toolCall: {
          id: toolCall.id,
          name: toolCall.name,
          arguments: toolCall.arguments,
          status: 'pending',
        },
      })

      return toolCall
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
      id: crypto.randomUUID(),
      model: this.model.id,
      content: fullContent,
      blocks,
      toolCalls: toolCalls.length > 0 ? toolCalls : undefined,
      usage,
      finishReason: finishReason === 'STOP' ? 'stop'
        : toolCalls.length > 0 ? 'tool_calls'
          : 'stop',
    }
  }
}

// ==================== Factory Function ====================

export function createGeminiAdapter(provider: Provider, model: Model): GeminiAdapter {
  return new GeminiAdapter(provider, model)
}
