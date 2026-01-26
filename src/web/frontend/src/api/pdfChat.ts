/**
 * PDF Chat API 客户端
 */
import api, { get, del } from './index'
import type {
  UploadResponse,
  SessionListResponse,
  SessionDetailResponse,
  MessageListResponse,
  DeleteResponse,
  SSEEvent,
  AnswerCitation
} from '@/types/pdfChat'

const BASE_URL = '/pdf-chat'

// 选区类型
export type SelectionType = 'text' | 'bbox' | 'table_cell' | 'element'

// 选区上下文
export interface SelectionContext {
  type: SelectionType
  text?: string
  page_index?: number
  bbox?: { x0: number; y0: number; x1: number; y1: number }
  element_id?: string
  row?: number
  col?: number
}

export const pdfChatApi = {
  /**
   * 上传PDF文件
   */
  async uploadPdf(file: File, title?: string): Promise<UploadResponse> {
    const formData = new FormData()
    formData.append('file', file)
    if (title) {
      formData.append('title', title)
    }

    const response = await api.post<UploadResponse>(`${BASE_URL}/upload`, formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      },
      timeout: 120000 // 2分钟超时（大文件上传）
    })

    return response.data
  },

  /**
   * 获取会话列表
   */
  async getSessions(limit = 20, offset = 0): Promise<SessionListResponse> {
    return get<SessionListResponse>(`${BASE_URL}/sessions`, { limit, offset })
  },

  /**
   * 获取会话详情
   */
  async getSession(sessionId: string): Promise<SessionDetailResponse> {
    return get<SessionDetailResponse>(`${BASE_URL}/sessions/${sessionId}`)
  },

  /**
   * 删除会话
   */
  async deleteSession(sessionId: string): Promise<DeleteResponse> {
    return del<DeleteResponse>(`${BASE_URL}/sessions/${sessionId}`)
  },

  /**
   * 发送消息并获取流式响应
   * 使用 Server-Sent Events (SSE)
   */
  async chat(
    sessionId: string,
    message: string,
    options: {
      selection?: SelectionContext
      onChunk: (content: string) => void
      onCitations?: (citations: AnswerCitation[]) => void
      onIntent?: (intent: string) => void
      onDone?: (messageId: string) => void
      onError?: (error: string) => void
    }
  ): Promise<void> {
    const { selection, onChunk, onCitations, onIntent, onDone, onError } = options

    const response = await fetch(`/api${BASE_URL}/sessions/${sessionId}/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ message, selection })
    })

    if (!response.ok) {
      const error = await response.text()
      onError?.(error)
      throw new Error(error)
    }

    const reader = response.body?.getReader()
    if (!reader) {
      throw new Error('No response body')
    }

    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      // 解析 SSE 事件
      const lines = buffer.split('\n\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const data = JSON.parse(line.slice(6)) as SSEEvent

            switch (data.type) {
              case 'chunk':
                onChunk(data.content)
                break
              case 'citations':
                onCitations?.(data.citations)
                break
              case 'intent':
                onIntent?.(data.intent)
                break
              case 'done':
                onDone?.(data.message_id)
                break
              case 'error':
                onError?.(data.content)
                break
            }
          } catch (e) {
            console.error('Failed to parse SSE event:', line, e)
          }
        }
      }
    }
  },

  /**
   * 获取消息历史
   */
  async getMessages(sessionId: string, limit = 50, offset = 0): Promise<MessageListResponse> {
    return get<MessageListResponse>(
      `${BASE_URL}/sessions/${sessionId}/messages`,
      { limit, offset }
    )
  },

  /**
   * 清空消息历史
   */
  async clearMessages(sessionId: string): Promise<DeleteResponse> {
    return del<DeleteResponse>(`${BASE_URL}/sessions/${sessionId}/messages`)
  }
}

export default pdfChatApi
