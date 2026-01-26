/**
 * PDF Chat 类型定义
 */

// 边界框
export interface BoundingBox {
  x0: number
  y0: number
  x1: number
  y1: number
}

// 引用标注
export interface AnswerCitation {
  element_id: string
  page_index: number
  bbox?: BoundingBox
  snippet?: string
  confidence: number
}

// 会话信息（列表项）
export interface PDFChatSessionInfo {
  id: string
  title: string
  filename: string
  page_count: number
  message_count: number
  last_message_at: string | null
  created_at: string
}

// 会话详情
export interface PDFChatSession {
  id: string
  title: string
  filename: string
  pdf_path: string
  page_count: number
  text_length: number
  indexed_chunks: number
  created_at: string
  updated_at: string | null
  last_message_at: string | null
}

// 聊天消息
export interface PDFChatMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  references: string[]
  citations?: AnswerCitation[]
  selection?: SelectionContext
  timestamp: string
}

// 选区上下文
export interface SelectionContext {
  type: 'text' | 'bbox' | 'table_cell' | 'element'
  text?: string
  page_index?: number
  bbox?: BoundingBox
  element_id?: string
  row?: number
  col?: number
}

// 上传响应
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

// 会话列表响应
export interface SessionListResponse {
  success: boolean
  sessions: PDFChatSessionInfo[]
  total: number
}

// 会话详情响应
export interface SessionDetailResponse {
  success: boolean
  session: PDFChatSession
}

// 消息列表响应
export interface MessageListResponse {
  success: boolean
  messages: PDFChatMessage[]
  total: number
}

// 删除响应
export interface DeleteResponse {
  success: boolean
  message: string
}

// SSE 事件类型
export type SSEEventType = 'chunk' | 'citations' | 'intent' | 'done' | 'error'

// SSE 事件
export interface SSEChunkEvent {
  type: 'chunk'
  content: string
}

export interface SSECitationsEvent {
  type: 'citations'
  citations: AnswerCitation[]
}

export interface SSEIntentEvent {
  type: 'intent'
  intent: string
}

export interface SSEDoneEvent {
  type: 'done'
  message_id: string
}

export interface SSEErrorEvent {
  type: 'error'
  content: string
}

export type SSEEvent = SSEChunkEvent | SSECitationsEvent | SSEIntentEvent | SSEDoneEvent | SSEErrorEvent
