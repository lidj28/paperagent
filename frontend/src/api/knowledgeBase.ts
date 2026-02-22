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
  chunk_method?: string
  top_k: number
  threshold: number
  semantic_weight?: number
  keyword_weight?: number
  rerank_strategy?: string
  reranker_model_id?: string
  reranker_provider_id?: string
  reranker_base_url?: string
  reranker_api_key?: string
  query_rewrite_enabled?: boolean
  index_type?: string
  enable_graph_rag?: boolean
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
  metadata_json?: string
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
  chunk_method?: string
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
  chunk_method?: string
  top_k?: number
  threshold?: number
  semantic_weight?: number
  keyword_weight?: number
  rerank_strategy?: string
  reranker_model_id?: string
  reranker_provider_id?: string
  reranker_base_url?: string
  reranker_api_key?: string
  query_rewrite_enabled?: boolean
  index_type?: string
  enable_graph_rag?: boolean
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
 * 导入目录
 */
export async function importDirectory(
  baseId: string,
  path: string,
  recursive: boolean = true,
): Promise<{ success: boolean; queued: number; skipped: number; files: any[] }> {
  const response = await api.post(`/kb/bases/${baseId}/directory`, { path, recursive })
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
 * 重新处理文档（增量更新）
 */
export async function reprocessItem(baseId: string, itemId: string): Promise<{
  success: boolean
  message: string
}> {
  const response = await api.post(`/kb/bases/${baseId}/items/${itemId}/reprocess`)
  return response.data
}

/**
 * SSE 监听条目处理进度
 *
 * 连接 /api/kb/bases/{baseId}/items/{itemId}/progress SSE 端点，
 * 实时推送 {status, progress, error, chunk_count}。
 *
 * @returns 一个关闭函数，调用即断开 SSE 连接
 */
export function watchItemProgress(
  baseId: string,
  itemId: string,
  onProgress: (data: { status: string; progress: number; error?: string; chunk_count?: number }) => void,
  onDone: (data: { status: string; progress: number; error?: string; chunk_count?: number }) => void,
  onError?: (err: Event) => void,
): () => void {
  const url = `/api/kb/bases/${baseId}/items/${itemId}/progress`
  const es = new EventSource(url)

  es.addEventListener('progress', (e: MessageEvent) => {
    try {
      onProgress(JSON.parse(e.data))
    } catch { /* ignore parse error */ }
  })

  es.addEventListener('done', (e: MessageEvent) => {
    try {
      onDone(JSON.parse(e.data))
    } catch { /* ignore */ }
    es.close()
  })

  es.onerror = (err) => {
    if (onError) onError(err)
    es.close()
  }

  return () => es.close()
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

// ==================== Graph RAG ====================

export interface GraphNode {
  id: string
  name: string
  type: string
  chunkCount: number
  properties?: Record<string, unknown>
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  relation: string
}

/**
 * 获取知识图谱可视化数据
 */
export async function getGraph(baseId: string, limit = 500): Promise<{
  success: boolean
  nodes: GraphNode[]
  edges: GraphEdge[]
}> {
  const response = await api.get(`/kb/bases/${baseId}/graph`, { params: { limit } })
  return response.data
}

/**
 * 获取实体关联的 chunks
 */
export async function getEntityChunks(baseId: string, entityId: string): Promise<{
  success: boolean
  chunks: Array<{ chunk_id: string; content: string; item_id: string; page?: number }>
}> {
  const response = await api.get(`/kb/bases/${baseId}/graph/entity/${entityId}/chunks`)
  return response.data
}
