/**
 * Prompt Templates API - 提示词模板 API 客户端
 */
import api from './client'
import type {
  PromptTemplate,
  PromptTemplateCreateRequest,
  PromptTemplateUpdateRequest,
} from '@/types/assistant'

interface TemplatesListResponse {
  success: boolean
  templates: PromptTemplate[]
}

interface TemplateResponse {
  success: boolean
  template: PromptTemplate
}

interface SuccessResponse {
  success: boolean
}

export async function getPromptTemplates(category?: string): Promise<TemplatesListResponse> {
  const response = await api.get('/prompt-templates', { params: category ? { category } : {} })
  return response.data
}

export async function searchPromptTemplates(q: string): Promise<TemplatesListResponse> {
  const response = await api.get('/prompt-templates/search', { params: { q } })
  return response.data
}

export async function createPromptTemplate(data: PromptTemplateCreateRequest): Promise<TemplateResponse> {
  const response = await api.post('/prompt-templates', data)
  return response.data
}

export async function updatePromptTemplate(id: string, data: PromptTemplateUpdateRequest): Promise<TemplateResponse> {
  const response = await api.put(`/prompt-templates/${id}`, data)
  return response.data
}

export async function deletePromptTemplate(id: string): Promise<SuccessResponse> {
  const response = await api.delete(`/prompt-templates/${id}`)
  return response.data
}
