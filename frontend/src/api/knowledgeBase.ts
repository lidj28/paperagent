/**
 * Knowledge Base API Client
 * 
 * 封装 /api/kb 后端接口调用
 */
import api from './client'

// ==================== Response Types ====================

export interface KBBaseResponse {
  id: string
  name: string
  description?: string
  chunk_size: number
  chunk_overlap: number
  top_k: number
  threshold: number
  document_count: number
  created_at: string
  updated_at: string
}

export interface KBItemResponse {
  id: string
  base_id: string
  type: string
  filename?: string
  file_size?: number
  mime_type?: string
  content?: string
  status: string
  progress?: number
  error?: string
  chunk_count?: number
  retry_count?: number
  created_at: string
  updated_at: string
}

export interface KBSearchResult {
  content: string
  score: number
  item_id: string
  source: string
  page?: number
  chunk_index?: number
  metadata?: Record<string, unknown>
}

// ==================== API Functions ====================

/**
 * 列出知识库
 */
export async function listBases(limit = 50, offset = 0): Promise<{
  success: boolean
  bases: KBBaseResponse[]
  total: number
}> {
  const response = await api.get('/kb/bases', { params: { limit, offset } })
  return response.data
}

/**
 * 创建知识库
 */
export async function createBase(data: {
  name: string
  description?: string
  chunk_size?: number
  chunk_overlap?: number
  top_k?: number
  threshold?: number
}): Promise<{ success: boolean; base: KBBaseResponse }> {
  const response = await api.post('/kb/bases', data)
  return response.data
}

/**
 * 获取知识库详情（含 items）
 */
export async function getBase(baseId: string): Promise<{
  success: boolean
  base: KBBaseResponse
  items: KBItemResponse[]
}> {
  const response = await api.get(`/kb/bases/${baseId}`)
  return response.data
}

/**
 * 更新知识库
 */
export async function updateBase(baseId: string, data: {
  name?: string
  description?: string
  chunk_size?: number
  chunk_overlap?: number
  top_k?: number
  threshold?: number
}): Promise<{ success: boolean; message: string }> {
  const response = await api.patch(`/kb/bases/${baseId}`, data)
  return response.data
}

/**
 * 删除知识库
 */
export async function deleteBase(baseId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/kb/bases/${baseId}`)
  return response.data
}

/**
 * 上传文件到知识库
 */
export async function uploadDocument(
  baseId: string,
  file: File,
  onProgress?: (progress: number) => void,
): Promise<{ success: boolean; item: KBItemResponse }> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await api.post(`/kb/bases/${baseId}/documents`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (e) => {
      if (onProgress && e.total) {
        onProgress(Math.round((e.loaded / e.total) * 100))
      }
    },
  })
  return response.data
}

/**
 * 添加 URL 到知识库
 */
export async function addUrl(
  baseId: string,
  url: string,
  title?: string,
): Promise<{ success: boolean; item: KBItemResponse }> {
  const response = await api.post(`/kb/bases/${baseId}/urls`, { url, title })
  return response.data
}

/**
 * 添加笔记到知识库
 */
export async function addNote(
  baseId: string,
  content: string,
  title?: string,
): Promise<{ success: boolean; item: KBItemResponse }> {
  const response = await api.post(`/kb/bases/${baseId}/notes`, { content, title })
  return response.data
}

/**
 * 列出知识库条目
 */
export async function listItems(baseId: string): Promise<{
  success: boolean
  items: KBItemResponse[]
  total: number
}> {
  const response = await api.get(`/kb/bases/${baseId}/items`)
  return response.data
}

/**
 * 查询条目处理状态
 */
export async function getItemStatus(baseId: string, itemId: string): Promise<{
  success: boolean
  status: string
  progress: number
  error?: string
  chunk_count?: number
}> {
  const response = await api.get(`/kb/bases/${baseId}/items/${itemId}/status`)
  return response.data
}

/**
 * 删除条目
 */
export async function deleteItem(baseId: string, itemId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.delete(`/kb/bases/${baseId}/items/${itemId}`)
  return response.data
}

/**
 * 重试失败的条目
 */
export async function retryItem(baseId: string, itemId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.post(`/kb/bases/${baseId}/items/${itemId}/retry`)
  return response.data
}

/**
 * 向量检索
 */
export async function search(
  query: string,
  baseIds: string[],
  topK?: number,
  threshold?: number,
): Promise<{
  query: string
  results: KBSearchResult[]
  total: number
}> {
  const response = await api.post('/kb/search', {
    query,
    base_ids: baseIds,
    top_k: topK,
    threshold,
  })
  return response.data
}
