import api from './client'

// ==================== Types ====================

export interface UploadResponse {
  success: boolean
  session_id: string
  title: string
  filename: string
  page_count: number
  text_length: number
  indexed_chunks: number
  created_at: string
}

export interface SessionInfo {
  id: string
  title: string
  filename: string
  page_count: number
  message_count: number
  last_message_at?: string
  created_at: string
}

export interface SessionDetail {
  id: string
  title: string
  filename: string
  pdf_path: string
  page_count: number
  text_length: number
  indexed_chunks: number
  created_at: string
  updated_at?: string
  last_message_at?: string
}

export interface ChatMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  references: string[]
  timestamp: string
}

export interface SelectionContext {
  text: string
  type?: 'TEXT' | 'BBOX' | 'TABLE_CELL' | 'ELEMENT'
  page?: number
  bbox?: number[]
}

export interface ChatEvent {
  type: 'chunk' | 'citations' | 'intent' | 'done' | 'error'
  content?: string
  data?: unknown
  message_id?: string
}

// ==================== API Functions ====================

/**
 * Upload a PDF file and create a chat session
 */
export async function uploadPdf(file: File, title?: string): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (title) {
    formData.append('title', title)
  }

  const response = await api.post('/pdf-chat/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return response.data
}

/**
 * List all PDF chat sessions
 */
export async function getSessions(limit = 20, offset = 0): Promise<{
  success: boolean
  sessions: SessionInfo[]
  total: number
}> {
  const response = await api.get('/pdf-chat/sessions', {
    params: { limit, offset },
  })
  return response.data
}

/**
 * Get session details
 */
export async function getSession(sessionId: string): Promise<{
  success: boolean
  session: SessionDetail
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}`)
  return response.data
}

/**
 * Get session PDF text content
 */
export async function getSessionText(sessionId: string, maxLength = 50000): Promise<{
  success: boolean
  text: string
  truncated: boolean
  total_length: number
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/text`, {
    params: { max_length: maxLength },
  })
  return response.data
}

/**
 * Delete a session
 */
export async function deleteSession(sessionId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/sessions/${sessionId}`)
  return response.data
}

/**
 * Rename a session
 */
export async function renameSession(sessionId: string, title: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.patch(`/pdf-chat/sessions/${sessionId}`, { title })
  return response.data
}

/**
 * Get message history for a session
 */
export async function getMessages(sessionId: string, limit = 50, offset = 0): Promise<{
  success: boolean
  messages: ChatMessage[]
  total: number
}> {
  const response = await api.get(`/pdf-chat/sessions/${sessionId}/messages`, {
    params: { limit, offset },
  })
  return response.data
}

/**
 * Clear all messages in a session
 */
export async function clearMessages(sessionId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/pdf-chat/sessions/${sessionId}/messages`)
  return response.data
}

/**
 * Get PDF file URL for viewing
 */
export function getPdfUrl(sessionId: string): string {
  // Construct the URL that Vite will proxy to the backend
  return `/api/pdf-chat/sessions/${sessionId}/pdf`
}

/**
 * Stream chat with SSE - returns an async generator
 */
export async function* streamChat(
  sessionId: string,
  message: string,
  selection?: SelectionContext
): AsyncGenerator<ChatEvent> {
  const response = await fetch(`/api/pdf-chat/sessions/${sessionId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, selection }),
  })

  if (!response.ok) {
    throw new Error(`Chat request failed: ${response.status}`)
  }

  const reader = response.body?.getReader()
  if (!reader) {
    throw new Error('Response body is not readable')
  }

  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      // Parse SSE events from buffer
      const lines = buffer.split('\n')
      buffer = lines.pop() || '' // Keep incomplete line in buffer

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = line.slice(6)
          if (data.trim()) {
            try {
              const event = JSON.parse(data) as ChatEvent
              yield event
            } catch {
              // Skip malformed JSON
            }
          }
        }
      }
    }
  } finally {
    reader.releaseLock()
  }
}
