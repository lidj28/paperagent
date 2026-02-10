/**
 * Memory API - 记忆管理 API 客户端
 */
import api from './client'
import type {
  MemoryFact,
  MemoryFactCreateRequest,
  MemoryFactUpdateRequest,
} from '@/types/assistant'

interface FactsListResponse {
  success: boolean
  facts: MemoryFact[]
}

interface FactResponse {
  success: boolean
  fact: MemoryFact
}

interface SuccessResponse {
  success: boolean
  deleted?: number
}

interface ExtractResponse {
  success: boolean
  extractedFacts: Array<{ category: string; content: string }>
  stats: { added: number; updated: number; skipped: number }
}

export async function getMemoryFacts(assistantId?: string): Promise<FactsListResponse> {
  const response = await api.get('/memory/facts', { params: assistantId ? { assistant_id: assistantId } : {} })
  return response.data
}

export async function addMemoryFact(data: MemoryFactCreateRequest): Promise<FactResponse> {
  const response = await api.post('/memory/facts', data)
  return response.data
}

export async function updateMemoryFact(id: string, data: MemoryFactUpdateRequest): Promise<FactResponse> {
  const response = await api.put(`/memory/facts/${id}`, data)
  return response.data
}

export async function deleteMemoryFact(id: string): Promise<SuccessResponse> {
  const response = await api.delete(`/memory/facts/${id}`)
  return response.data
}

export async function clearMemoryFacts(assistantId?: string): Promise<SuccessResponse> {
  const response = await api.delete('/memory/facts', { params: assistantId ? { assistant_id: assistantId } : {} })
  return response.data
}

export async function extractFacts(
  messages: Array<{ role: string; content: string }>,
  assistantId?: string,
  topicId?: string,
): Promise<ExtractResponse> {
  const response = await api.post('/memory/extract', {
    messages,
    assistant_id: assistantId,
    topic_id: topicId,
  })
  return response.data
}
