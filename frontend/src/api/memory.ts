/**
 * Memory API - 记忆管理 API 客户端
 */
import api from './client'
import type {
  MemoryFact,
  MemoryFactCreateRequest,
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

export async function getMemoryFacts(assistantId?: string): Promise<FactsListResponse> {
  const response = await api.get('/memory/facts', { params: assistantId ? { assistant_id: assistantId } : {} })
  return response.data
}

export async function addMemoryFact(data: MemoryFactCreateRequest): Promise<FactResponse> {
  const response = await api.post('/memory/facts', data)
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
