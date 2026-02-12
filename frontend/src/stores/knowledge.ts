/**
 * Knowledge Base Store
 * 使用真实后端 API（/api/kb）
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type {
  KnowledgeBase,
  KnowledgeItem,
  ProcessingStatus,
  RAGSearchResponse,
  RAGSearchRequest,
} from '@/types/knowledge'
import * as kbApi from '@/api/knowledgeBase'
import type { KBBaseResponse, KBItemResponse } from '@/api/knowledgeBase'

// ==================== Helpers ====================

/** 把后端 snake_case 响应转换为前端 KnowledgeBase 类型 */
function mapBase(b: KBBaseResponse, items?: KBItemResponse[]): KnowledgeBase {
  return {
    id: b.id,
    name: b.name,
    description: b.description,
    embeddingModelId: '',
    embeddingProviderId: '',
    chunkSize: b.chunk_size,
    chunkOverlap: b.chunk_overlap,
    topK: b.top_k,
    threshold: b.threshold,
    items: items ? items.map(mapItem) : [],
    documentCount: b.document_count,
    createdAt: b.created_at,
    updatedAt: b.updated_at,
  }
}

function mapItem(i: KBItemResponse): KnowledgeItem {
  return {
    id: i.id,
    baseId: i.base_id,
    type: (i.type as KnowledgeItem['type']) || 'file',
    content: i.content || i.filename || '',
    filename: i.filename,
    fileSize: i.file_size,
    mimeType: i.mime_type,
    status: (i.status as ProcessingStatus) || 'pending',
    progress: i.progress,
    error: i.error,
    chunkCount: i.chunk_count,
    retryCount: i.retry_count,
    createdAt: new Date(i.created_at).getTime(),
    updatedAt: new Date(i.updated_at).getTime(),
  }
}

// ==================== Store ====================

export const useKnowledgeStore = defineStore('knowledge', () => {
  const bases = ref<Map<string, KnowledgeBase>>(new Map())
  const activeBaseId = ref<string | null>(null)
  const isProcessing = ref(false)
  const isLoading = ref(false)
  const error = ref<string | null>(null)

  // Polling timers for processing items
  const pollingTimers = ref<Map<string, ReturnType<typeof setInterval>>>(new Map())

  // ==================== Getters ====================

  const allBases = computed(() => Array.from(bases.value.values()))

  const activeBase = computed(() => {
    if (!activeBaseId.value) return null
    return bases.value.get(activeBaseId.value) || null
  })

  const totalDocuments = computed(() =>
    allBases.value.reduce((sum, base) => sum + base.documentCount, 0)
  )

  const activeJobs = computed(() => {
    const jobs: KnowledgeItem[] = []
    for (const base of bases.value.values()) {
      jobs.push(...base.items.filter(i => i.status === 'processing' || i.status === 'pending'))
    }
    return jobs
  })

  // ==================== Actions ====================

  function getBase(baseId: string): KnowledgeBase | undefined {
    return bases.value.get(baseId)
  }

  function setActiveBase(baseId: string | null): void {
    activeBaseId.value = baseId
  }

  /** 从后端加载所有知识库列表 */
  async function fetchBases(): Promise<void> {
    isLoading.value = true
    error.value = null
    try {
      const res = await kbApi.listBases()
      const newMap = new Map<string, KnowledgeBase>()
      for (const b of res.bases) {
        // 保留已有的 items（避免列表接口没返回 items 时丢失）
        const existing = bases.value.get(b.id)
        newMap.set(b.id, mapBase(b, existing ? undefined : []))
        if (existing) {
          newMap.get(b.id)!.items = existing.items
        }
      }
      bases.value = newMap
    } catch (e: any) {
      error.value = e.message || '加载知识库失败'
      console.error('[KB Store] fetchBases error:', e)
    } finally {
      isLoading.value = false
    }
  }

  /** 从后端获取单个知识库详情（含 items） */
  async function fetchBaseDetail(baseId: string): Promise<KnowledgeBase | null> {
    try {
      const res = await kbApi.getBase(baseId)
      const base = mapBase(res.base, res.items)
      bases.value.set(baseId, base)

      // 如果有处理中的条目，开始轮询
      const hasProcessing = base.items.some(i => i.status === 'processing' || i.status === 'pending')
      if (hasProcessing) {
        startPolling(baseId)
      }

      return base
    } catch (e: any) {
      console.error('[KB Store] fetchBaseDetail error:', e)
      return null
    }
  }

  async function createBase(data: Partial<KnowledgeBase>): Promise<KnowledgeBase> {
    const res = await kbApi.createBase({
      name: data.name || '新知识库',
      description: data.description,
      chunk_size: data.chunkSize,
      chunk_overlap: data.chunkOverlap,
      top_k: data.topK,
      threshold: data.threshold,
    })
    const base = mapBase(res.base)
    bases.value.set(base.id, base)
    return base
  }

  async function updateBase(baseId: string, updates: Partial<KnowledgeBase>): Promise<void> {
    await kbApi.updateBase(baseId, {
      name: updates.name,
      description: updates.description,
      chunk_size: updates.chunkSize,
      chunk_overlap: updates.chunkOverlap,
      top_k: updates.topK,
      threshold: updates.threshold,
    })
    // 更新本地状态
    const base = bases.value.get(baseId)
    if (base) {
      Object.assign(base, updates, { updatedAt: new Date().toISOString() })
    }
  }

  async function deleteBase(baseId: string): Promise<void> {
    await kbApi.deleteBase(baseId)
    stopPolling(baseId)
    bases.value.delete(baseId)
    if (activeBaseId.value === baseId) {
      activeBaseId.value = null
    }
  }

  // ==================== Item Operations ====================

  async function addDocument(baseId: string, file: File): Promise<KnowledgeItem> {
    const res = await kbApi.uploadDocument(baseId, file)
    const item = mapItem(res.item)
    const base = bases.value.get(baseId)
    if (base) {
      base.items.push(item)
      base.documentCount++
      base.updatedAt = new Date().toISOString()
    }
    // 开始轮询状态
    startPolling(baseId)
    return item
  }

  async function addUrl(baseId: string, url: string): Promise<KnowledgeItem> {
    const res = await kbApi.addUrl(baseId, url)
    const item = mapItem(res.item)
    const base = bases.value.get(baseId)
    if (base) {
      base.items.push(item)
      base.documentCount++
      base.updatedAt = new Date().toISOString()
    }
    startPolling(baseId)
    return item
  }

  async function addNote(baseId: string, content: string, title?: string): Promise<KnowledgeItem> {
    const res = await kbApi.addNote(baseId, content, title)
    const item = mapItem(res.item)
    const base = bases.value.get(baseId)
    if (base) {
      base.items.push(item)
      base.documentCount++
      base.updatedAt = new Date().toISOString()
    }
    return item
  }

  async function removeItem(baseId: string, itemId: string): Promise<void> {
    await kbApi.deleteItem(baseId, itemId)
    const base = bases.value.get(baseId)
    if (base) {
      const idx = base.items.findIndex(i => i.id === itemId)
      if (idx !== -1) {
        base.items.splice(idx, 1)
        base.documentCount = Math.max(0, base.documentCount - 1)
        base.updatedAt = new Date().toISOString()
      }
    }
  }

  async function retryItem(baseId: string, itemId: string): Promise<void> {
    await kbApi.retryItem(baseId, itemId)
    const base = bases.value.get(baseId)
    if (base) {
      const item = base.items.find(i => i.id === itemId)
      if (item) {
        item.status = 'pending'
        item.progress = 0
        item.error = undefined
      }
    }
    startPolling(baseId)
  }

  // ==================== Polling ====================

  function startPolling(baseId: string) {
    if (pollingTimers.value.has(baseId)) return
    isProcessing.value = true

    const timer = setInterval(async () => {
      try {
        const res = await kbApi.listItems(baseId)
        const base = bases.value.get(baseId)
        if (!base) {
          stopPolling(baseId)
          return
        }

        // 更新 items
        base.items = res.items.map(mapItem)
        base.documentCount = res.total

        // 检查是否还有处理中的
        const hasProcessing = base.items.some(i => i.status === 'processing' || i.status === 'pending')
        if (!hasProcessing) {
          stopPolling(baseId)
        }
      } catch (e) {
        console.error('[KB Store] polling error:', e)
      }
    }, 3000)

    pollingTimers.value.set(baseId, timer)
  }

  function stopPolling(baseId: string) {
    const timer = pollingTimers.value.get(baseId)
    if (timer) {
      clearInterval(timer)
      pollingTimers.value.delete(baseId)
    }
    // 更新全局 processing 状态
    if (pollingTimers.value.size === 0) {
      isProcessing.value = false
    }
  }

  // ==================== Search ====================

  async function searchKB(request: RAGSearchRequest): Promise<RAGSearchResponse> {
    const res = await kbApi.search(
      request.query,
      request.baseIds,
      request.topK,
      request.threshold,
    )
    return {
      results: res.results.map(r => ({
        content: r.content,
        score: r.score,
        itemId: r.item_id,
        source: r.source,
        page: r.page,
        chunkIndex: r.chunk_index,
        metadata: r.metadata,
      })),
      totalMatches: res.total,
      searchTime: 0,
    }
  }

  // ==================== Query Helpers ====================

  function getItemsByStatus(baseId: string, status: ProcessingStatus): KnowledgeItem[] {
    const base = bases.value.get(baseId)
    if (!base) return []
    return base.items.filter(i => i.status === status)
  }

  // ==================== Init ====================

  // 自动加载，并恢复所有知识库的处理状态
  fetchBases().then(() => {
    // 刷新后恢复：为有文档的 KB 获取详情，自动重启轮询
    for (const base of bases.value.values()) {
      if (base.documentCount > 0) {
        fetchBaseDetail(base.id)
      }
    }
  })

  return {
    // State
    bases,
    activeBaseId,
    isProcessing,
    isLoading,
    error,

    // Getters
    allBases,
    activeBase,
    totalDocuments,
    activeJobs,

    // Actions
    getBase,
    setActiveBase,
    fetchBases,
    fetchBaseDetail,
    createBase,
    updateBase,
    deleteBase,

    // Item operations
    addDocument,
    addUrl,
    addNote,
    removeItem,
    retryItem,

    // Search
    search: searchKB,

    // Query helpers
    getItemsByStatus,
  }
})
