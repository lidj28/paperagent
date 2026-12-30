/**
 * Assistants API - 助手管理 API 客户端
 */
import api from './client'
import type {
  Assistant,
  AssistantCreateRequest,
  AssistantUpdateRequest,
  Topic,
  TopicCreateRequest,
  TopicUpdateRequest,
  TopicMessage,
} from '@/types/assistant'

// ==================== Response Types ====================

interface AssistantsListResponse {
  success: boolean
  assistants: Assistant[]
}

interface AssistantResponse {
  success: boolean
  assistant: Assistant
}

interface TopicsListResponse {
  success: boolean
  topics: Topic[]
}

interface TopicResponse {
  success: boolean
  topic: Topic
}

interface MessagesResponse {
  success: boolean
  messages: TopicMessage[]
  tokenEstimate: number
}

interface SuccessResponse {
  success: boolean
  deleted?: number
}

// ==================== Assistant API ====================

export async function getAssistants(): Promise<AssistantsListResponse> {
  const response = await api.get('/assistants')
  return response.data
}

export async function createAssistant(data: AssistantCreateRequest): Promise<AssistantResponse> {
  const response = await api.post('/assistants', data)
  return response.data
}

export async function updateAssistant(id: string, data: AssistantUpdateRequest): Promise<AssistantResponse> {
  const response = await api.put(`/assistants/${id}`, data)
  return response.data
}

export async function deleteAssistant(id: string): Promise<SuccessResponse> {
  const response = await api.delete(`/assistants/${id}`)
  return response.data
}

export async function setDefaultAssistant(id: string): Promise<SuccessResponse> {
  const response = await api.post(`/assistants/${id}/set-default`)
  return response.data
}

// ==================== Topic API ====================

export async function getTopics(assistantId: string): Promise<TopicsListResponse> {
  const response = await api.get(`/assistants/${assistantId}/topics`)
  return response.data
}

export async function createTopic(assistantId: string, data?: TopicCreateRequest): Promise<TopicResponse> {
  const response = await api.post(`/assistants/${assistantId}/topics`, data ?? {})
  return response.data
}

export async function updateTopic(topicId: string, data: TopicUpdateRequest): Promise<TopicResponse> {
  const response = await api.put(`/topics/${topicId}`, data)
  return response.data
}

export async function deleteTopic(topicId: string): Promise<SuccessResponse> {
  const response = await api.delete(`/topics/${topicId}`)
  return response.data
}

// ==================== Topic Message API ====================

export async function getTopicMessages(topicId: string, limit = 50, offset = 0): Promise<MessagesResponse> {
  const response = await api.get(`/topics/${topicId}/messages`, { params: { limit, offset } })
  return response.data
}

export async function insertContextClear(topicId: string): Promise<SuccessResponse> {
  const response = await api.post(`/topics/${topicId}/context-clear`)
  return response.data
}

interface CompactResponse {
  success: boolean
  summary: string
  message: TopicMessage
}

/** 压缩上下文：把当前有效历史总结为摘要并插入 __COMPACT__ 边界消息。
 *  LLM 摘要生成较慢，放宽超时；非幂等请求禁止自动重试。 */
export async function compactTopic(
  topicId: string,
  overrides?: { providerId?: string; modelId?: string },
): Promise<CompactResponse> {
  const response = await api.post(
    `/topics/${topicId}/compact`,
    {
      provider_id: overrides?.providerId,
      model_id: overrides?.modelId,
    },
    { timeout: 180000, _noRetry: true } as Record<string, unknown>,
  )
  return response.data
}

export async function deleteMessagesFrom(topicId: string, messageId: string): Promise<SuccessResponse> {
  const response = await api.delete(`/topics/${topicId}/messages/from/${messageId}`)
  return response.data
}

/** 切换某条回复展示的版本（重新生成产生的多版本） */
export async function setMessageVersion(
  topicId: string,
  messageId: string,
  index: number,
): Promise<{ success: boolean; message: TopicMessage }> {
  const response = await api.put(`/topics/${topicId}/messages/${messageId}/version`, { index })
  return response.data
}
