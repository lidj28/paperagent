/**
 * Enhanced Knowledge Base Store
 * RAG knowledge base management with backend integration
 * Aligned with Cherry-Studio's knowledge architecture
 */
import { defineStore } from 'pinia'
import { ref, computed, shallowRef } from 'vue'
import type {
  KnowledgeBase,
  KnowledgeItem,
  ProcessingStatus,
  RAGResult,
  RAGSearchRequest,
  RAGSearchResponse,
  KnowledgeBackend,
  ProcessingJob,
  RerankStrategy,
  EmbeddingModel,
} from '@/types/knowledge'
import { DEFAULT_KNOWLEDGE_CONFIG } from '@/types/knowledge'

const STORAGE_KEY = 'paperagent_knowledge_bases'
const EMBEDDING_MODELS_KEY = 'paperagent_embedding_models'

// ==================== Mock Backend (for development) ====================

class MockKnowledgeBackend implements KnowledgeBackend {
  async createBase(data: Partial<KnowledgeBase>): Promise<KnowledgeBase> {
    const now = new Date().toISOString()
    return {
      id: crypto.randomUUID(),
      name: data.name || 'New Knowledge Base',
      description: data.description,
      embeddingModelId: data.embeddingModelId || '',
      embeddingProviderId: data.embeddingProviderId || '',
      chunkSize: data.chunkSize || DEFAULT_KNOWLEDGE_CONFIG.chunkSize,
      chunkOverlap: data.chunkOverlap || DEFAULT_KNOWLEDGE_CONFIG.chunkOverlap,
      topK: data.topK || DEFAULT_KNOWLEDGE_CONFIG.topK,
      threshold: data.threshold || DEFAULT_KNOWLEDGE_CONFIG.threshold,
      items: [],
      documentCount: 0,
      createdAt: now,
      updatedAt: now,
    }
  }

  async updateBase(_baseId: string, _data: Partial<KnowledgeBase>): Promise<void> {
    // Mock implementation
  }

  async deleteBase(_baseId: string): Promise<void> {
    // Mock implementation
  }

  async listBases(): Promise<KnowledgeBase[]> {
    return []
  }

  async getBase(_baseId: string): Promise<KnowledgeBase | null> {
    return null
  }

  async addDocument(_baseId: string, file: File): Promise<KnowledgeItem> {
    const now = Date.now()
    return {
      id: crypto.randomUUID(),
      baseId: _baseId,
      type: 'file',
      content: file.name,
      filename: file.name,
      fileSize: file.size,
      mimeType: file.type,
      status: 'pending',
      createdAt: now,
      updatedAt: now,
    }
  }

  async addUrl(_baseId: string, url: string): Promise<KnowledgeItem> {
    const now = Date.now()
    return {
      id: crypto.randomUUID(),
      baseId: _baseId,
      type: 'url',
      content: url,
      status: 'pending',
      createdAt: now,
      updatedAt: now,
    }
  }

  async removeDocument(_baseId: string, _itemId: string): Promise<void> {
    // Mock implementation
  }

  async getDocumentStatus(_baseId: string, _itemId: string): Promise<ProcessingStatus> {
    return 'pending'
  }

  async search(_request: RAGSearchRequest): Promise<RAGSearchResponse> {
    return {
      results: [],
      totalMatches: 0,
      searchTime: 0,
    }
  }

  async embed(request: { texts: string[]; model: string }): Promise<{
    embeddings: number[][]
    model: string
    usage: { totalTokens: number }
  }> {
    // Return random embeddings for mock
    return {
      embeddings: request.texts.map(() => Array(1536).fill(0).map(() => Math.random())),
      model: request.model,
      usage: { totalTokens: request.texts.length * 10 },
    }
  }
}

// ==================== Real Backend (HTTP API) ====================

class HttpKnowledgeBackend implements KnowledgeBackend {
  constructor(private baseUrl: string) {}

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const response = await fetch(`${this.baseUrl}${endpoint}`, {
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
      ...options,
    })

    if (!response.ok) {
      throw new Error(`API error: ${response.status}`)
    }

    return response.json()
  }

  async createBase(data: Partial<KnowledgeBase>): Promise<KnowledgeBase> {
    return this.request('/knowledge/bases', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  }

  async updateBase(baseId: string, data: Partial<KnowledgeBase>): Promise<void> {
    await this.request(`/knowledge/bases/${baseId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  }

  async deleteBase(baseId: string): Promise<void> {
    await this.request(`/knowledge/bases/${baseId}`, {
      method: 'DELETE',
    })
  }

  async listBases(): Promise<KnowledgeBase[]> {
    return this.request('/knowledge/bases')
  }

  async getBase(baseId: string): Promise<KnowledgeBase | null> {
    try {
      return await this.request(`/knowledge/bases/${baseId}`)
    } catch {
      return null
    }
  }

  async addDocument(baseId: string, file: File): Promise<KnowledgeItem> {
    const formData = new FormData()
    formData.append('file', file)

    const response = await fetch(
      `${this.baseUrl}/knowledge/bases/${baseId}/documents`,
      {
        method: 'POST',
        body: formData,
      }
    )

    if (!response.ok) {
      throw new Error(`Upload failed: ${response.status}`)
    }

    return response.json()
  }

  async addUrl(baseId: string, url: string): Promise<KnowledgeItem> {
    return this.request(`/knowledge/bases/${baseId}/urls`, {
      method: 'POST',
      body: JSON.stringify({ url }),
    })
  }

  async removeDocument(baseId: string, itemId: string): Promise<void> {
    await this.request(`/knowledge/bases/${baseId}/documents/${itemId}`, {
      method: 'DELETE',
    })
  }

  async getDocumentStatus(
    baseId: string,
    itemId: string
  ): Promise<ProcessingStatus> {
    const result = await this.request<{ status: ProcessingStatus }>(
      `/knowledge/bases/${baseId}/documents/${itemId}/status`
    )
    return result.status
  }

  async search(request: RAGSearchRequest): Promise<RAGSearchResponse> {
    return this.request('/knowledge/search', {
      method: 'POST',
      body: JSON.stringify(request),
    })
  }

  async embed(request: { texts: string[]; model: string }): Promise<{
    embeddings: number[][]
    model: string
    usage: { totalTokens: number }
  }> {
    return this.request('/knowledge/embed', {
      method: 'POST',
      body: JSON.stringify(request),
    })
  }
}

// ==================== Store Definition ====================

export const useKnowledgeStore = defineStore('knowledge', () => {
  // ==================== State ====================
  const bases = ref<Map<string, KnowledgeBase>>(new Map())
  const activeBaseId = ref<string | null>(null)
  const isProcessing = ref(false)
  const processingJobs = ref<Map<string, ProcessingJob>>(new Map())
  const embeddingModels = ref<EmbeddingModel[]>([])

  // Backend instance
  const backend = shallowRef<KnowledgeBackend>(new MockKnowledgeBackend())

  // Configuration
  const config = ref({
    defaultRerank: 'none' as RerankStrategy,
    defaultCandidateCount: 20,
    backendUrl: '',
    useBackend: false,
  })

  // Event listeners
  const eventListeners = new Map<string, Set<(data: any) => void>>()

  // ==================== Getters ====================

  const allBases = computed(() => Array.from(bases.value.values()))

  const activeBase = computed(() => {
    if (!activeBaseId.value) return null
    return bases.value.get(activeBaseId.value) || null
  })

  const totalDocuments = computed(() => {
    return allBases.value.reduce((sum, base) => sum + base.documentCount, 0)
  })

  const activeJobs = computed(() =>
    Array.from(processingJobs.value.values()).filter(
      (j) => j.status === 'processing'
    )
  )

  // ==================== Backend Configuration ====================

  function setBackend(url: string): void {
    config.value.backendUrl = url
    config.value.useBackend = true
    backend.value = new HttpKnowledgeBackend(url)
    emit('backend:changed', { url })
  }

  function useMockBackend(): void {
    config.value.useBackend = false
    backend.value = new MockKnowledgeBackend()
    emit('backend:changed', { mock: true })
  }

  // ==================== Knowledge Base Operations ====================

  function getBase(baseId: string): KnowledgeBase | undefined {
    return bases.value.get(baseId)
  }

  async function createBase(data: Partial<KnowledgeBase>): Promise<KnowledgeBase> {
    let base: KnowledgeBase

    if (config.value.useBackend) {
      base = await backend.value.createBase(data)
    } else {
      const now = new Date().toISOString()
      base = {
        id: crypto.randomUUID(),
        name: data.name || 'New Knowledge Base',
        description: data.description,
        embeddingModelId: data.embeddingModelId || '',
        embeddingProviderId: data.embeddingProviderId || '',
        chunkSize: data.chunkSize || DEFAULT_KNOWLEDGE_CONFIG.chunkSize,
        chunkOverlap: data.chunkOverlap || DEFAULT_KNOWLEDGE_CONFIG.chunkOverlap,
        topK: data.topK || DEFAULT_KNOWLEDGE_CONFIG.topK,
        threshold: data.threshold || DEFAULT_KNOWLEDGE_CONFIG.threshold,
        items: [],
        documentCount: 0,
        createdAt: now,
        updatedAt: now,
      }
    }

    bases.value.set(base.id, base)
    persist()
    emit('base:created', base)
    return base
  }

  async function updateBase(
    baseId: string,
    updates: Partial<KnowledgeBase>
  ): Promise<void> {
    if (config.value.useBackend) {
      await backend.value.updateBase(baseId, updates)
    }

    const base = bases.value.get(baseId)
    if (base) {
      Object.assign(base, updates, { updatedAt: new Date().toISOString() })
      persist()
      emit('base:updated', { baseId, updates })
    }
  }

  async function deleteBase(baseId: string): Promise<void> {
    if (config.value.useBackend) {
      await backend.value.deleteBase(baseId)
    }

    bases.value.delete(baseId)
    if (activeBaseId.value === baseId) {
      activeBaseId.value = null
    }
    persist()
    emit('base:deleted', baseId)
  }

  function setActiveBase(baseId: string | null): void {
    activeBaseId.value = baseId
  }

  // ==================== Item Operations ====================

  async function addDocument(
    baseId: string,
    file: File
  ): Promise<KnowledgeItem> {
    const base = bases.value.get(baseId)
    if (!base) throw new Error('Knowledge base not found')

    let item: KnowledgeItem

    if (config.value.useBackend) {
      item = await backend.value.addDocument(baseId, file)
    } else {
      const now = Date.now()
      item = {
        id: crypto.randomUUID(),
        baseId,
        type: 'file',
        content: file.name,
        filename: file.name,
        fileSize: file.size,
        mimeType: file.type,
        status: 'pending',
        createdAt: now,
        updatedAt: now,
      }
    }

    base.items.push(item)
    base.documentCount++
    base.updatedAt = new Date().toISOString()
    persist()

    // Start processing job
    startProcessingJob(baseId, item.id)

    emit('item:added', { baseId, item })
    return item
  }

  async function addUrl(baseId: string, url: string): Promise<KnowledgeItem> {
    const base = bases.value.get(baseId)
    if (!base) throw new Error('Knowledge base not found')

    let item: KnowledgeItem

    if (config.value.useBackend) {
      item = await backend.value.addUrl(baseId, url)
    } else {
      const now = Date.now()
      item = {
        id: crypto.randomUUID(),
        baseId,
        type: 'url',
        content: url,
        status: 'pending',
        createdAt: now,
        updatedAt: now,
      }
    }

    base.items.push(item)
    base.documentCount++
    base.updatedAt = new Date().toISOString()
    persist()

    startProcessingJob(baseId, item.id)

    emit('item:added', { baseId, item })
    return item
  }

  function addNote(baseId: string, content: string): KnowledgeItem {
    const base = bases.value.get(baseId)
    if (!base) throw new Error('Knowledge base not found')

    const now = Date.now()
    const item: KnowledgeItem = {
      id: crypto.randomUUID(),
      baseId,
      type: 'note',
      content,
      status: 'completed',
      createdAt: now,
      updatedAt: now,
    }

    base.items.push(item)
    base.documentCount++
    base.updatedAt = new Date().toISOString()
    persist()

    emit('item:added', { baseId, item })
    return item
  }

  async function removeItem(baseId: string, itemId: string): Promise<void> {
    if (config.value.useBackend) {
      await backend.value.removeDocument(baseId, itemId)
    }

    const base = bases.value.get(baseId)
    if (!base) return

    const index = base.items.findIndex((i) => i.id === itemId)
    if (index !== -1) {
      base.items.splice(index, 1)
      base.documentCount = Math.max(0, base.documentCount - 1)
      base.updatedAt = new Date().toISOString()
      persist()
      emit('item:removed', { baseId, itemId })
    }
  }

  function setItemStatus(
    baseId: string,
    itemId: string,
    status: ProcessingStatus,
    progress?: number,
    error?: string
  ): void {
    const base = bases.value.get(baseId)
    if (!base) return

    const item = base.items.find((i) => i.id === itemId)
    if (item) {
      item.status = status
      if (progress !== undefined) item.progress = progress
      if (error !== undefined) item.error = error
      item.updatedAt = Date.now()
      emit('item:status:changed', { baseId, itemId, status })
    }
  }

  // ==================== Processing Jobs ====================

  function startProcessingJob(baseId: string, itemId: string): void {
    const jobId = `${baseId}:${itemId}`
    const job: ProcessingJob = {
      id: jobId,
      baseId,
      itemId,
      status: 'processing',
      progress: 0,
      currentStep: 'Starting...',
      startedAt: Date.now(),
    }

    processingJobs.value.set(jobId, job)
    isProcessing.value = true

    setItemStatus(baseId, itemId, 'processing')
    emit('job:started', job)

    // Mock processing simulation (would be replaced with real processing)
    simulateProcessing(job)
  }

  function updateJob(
    jobId: string,
    updates: Partial<ProcessingJob>
  ): void {
    const job = processingJobs.value.get(jobId)
    if (job) {
      Object.assign(job, updates)
      emit('job:progress', job)
    }
  }

  function completeJob(jobId: string, success: boolean, error?: string): void {
    const job = processingJobs.value.get(jobId)
    if (job) {
      job.status = success ? 'completed' : 'failed'
      job.completedAt = Date.now()
      if (error) job.error = error

      setItemStatus(
        job.baseId,
        job.itemId,
        success ? 'completed' : 'failed',
        100,
        error
      )

      emit('job:completed', job)

      // Update processing flag
      const hasActiveJobs = Array.from(processingJobs.value.values()).some(
        (j) => j.status === 'processing'
      )
      isProcessing.value = hasActiveJobs
    }
  }

  async function simulateProcessing(job: ProcessingJob): Promise<void> {
    const steps = [
      'Reading file...',
      'Extracting text...',
      'Chunking content...',
      'Generating embeddings...',
      'Storing vectors...',
    ]

    for (let i = 0; i < steps.length; i++) {
      await new Promise((r) => setTimeout(r, 500))
      updateJob(job.id, {
        progress: ((i + 1) / steps.length) * 100,
        currentStep: steps[i],
      })
    }

    completeJob(job.id, true)
  }

  // ==================== Search Operations ====================

  async function search(request: RAGSearchRequest): Promise<RAGSearchResponse> {
    if (config.value.useBackend) {
      return backend.value.search(request)
    }

    // Local search implementation (mock)
    const results: RAGResult[] = []
    const startTime = Date.now()

    for (const baseId of request.baseIds) {
      const base = bases.value.get(baseId)
      if (!base) continue

      // Simple keyword search in items
      for (const item of base.items) {
        if (item.status !== 'completed') continue

        const content = item.content.toLowerCase()
        const query = request.query.toLowerCase()

        if (content.includes(query)) {
          results.push({
            content: item.content,
            score: 0.8,
            itemId: item.id,
            source: item.filename || item.content.slice(0, 50),
          })
        }
      }
    }

    // Apply threshold
    const threshold = request.threshold ?? DEFAULT_KNOWLEDGE_CONFIG.threshold
    const filtered = results.filter((r) => r.score >= threshold)

    // Apply topK
    const topK = request.topK ?? DEFAULT_KNOWLEDGE_CONFIG.topK
    const limited = filtered.slice(0, topK)

    // Apply reranking if configured
    let rerankTime: number | undefined
    if (request.rerank && request.rerank !== 'none') {
      const rerankStart = Date.now()
      // Mock reranking - would call real reranker
      limited.forEach((r, i) => {
        r.rerankScore = r.score * (1 - i * 0.05)
      })
      limited.sort((a, b) => (b.rerankScore || 0) - (a.rerankScore || 0))
      rerankTime = Date.now() - rerankStart
    }

    return {
      results: limited,
      totalMatches: filtered.length,
      searchTime: Date.now() - startTime,
      rerankTime,
    }
  }

  // ==================== Batch Operations ====================

  async function addFiles(
    baseId: string,
    files: File[]
  ): Promise<KnowledgeItem[]> {
    const items: KnowledgeItem[] = []

    for (const file of files) {
      const item = await addDocument(baseId, file)
      items.push(item)
    }

    return items
  }

  // ==================== Query Operations ====================

  function getItemsByStatus(
    baseId: string,
    status: ProcessingStatus
  ): KnowledgeItem[] {
    const base = bases.value.get(baseId)
    if (!base) return []
    return base.items.filter((i) => i.status === status)
  }

  function getPendingItems(): KnowledgeItem[] {
    const pending: KnowledgeItem[] = []
    for (const base of bases.value.values()) {
      pending.push(...base.items.filter((i) => i.status === 'pending'))
    }
    return pending
  }

  function getProcessingItems(): KnowledgeItem[] {
    const processing: KnowledgeItem[] = []
    for (const base of bases.value.values()) {
      processing.push(...base.items.filter((i) => i.status === 'processing'))
    }
    return processing
  }

  // ==================== Embedding Models ====================

  function setEmbeddingModels(models: EmbeddingModel[]): void {
    embeddingModels.value = models
    try {
      localStorage.setItem(EMBEDDING_MODELS_KEY, JSON.stringify(models))
    } catch (e) {
      console.error('Failed to persist embedding models:', e)
    }
  }

  function loadEmbeddingModels(): void {
    try {
      const data = localStorage.getItem(EMBEDDING_MODELS_KEY)
      if (data) {
        embeddingModels.value = JSON.parse(data)
      }
    } catch (e) {
      console.error('Failed to load embedding models:', e)
    }
  }

  // ==================== Event System ====================

  function on(event: string, handler: (data: any) => void): () => void {
    if (!eventListeners.has(event)) {
      eventListeners.set(event, new Set())
    }
    eventListeners.get(event)!.add(handler)

    return () => {
      eventListeners.get(event)?.delete(handler)
    }
  }

  function emit(event: string, data: any): void {
    eventListeners.get(event)?.forEach((handler) => handler(data))
  }

  // ==================== Persistence ====================

  function persist(): void {
    try {
      const data = Array.from(bases.value.values())
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist knowledge bases:', e)
    }
  }

  function load(): void {
    try {
      const data = localStorage.getItem(STORAGE_KEY)
      if (data) {
        const parsed: KnowledgeBase[] = JSON.parse(data)
        bases.value = new Map(parsed.map((b) => [b.id, b]))
      }
      loadEmbeddingModels()
    } catch (e) {
      console.error('Failed to load knowledge bases:', e)
    }
  }

  // Initialize
  load()

  return {
    // State
    bases,
    activeBaseId,
    isProcessing,
    processingJobs,
    embeddingModels,
    config,

    // Getters
    allBases,
    activeBase,
    totalDocuments,
    activeJobs,

    // Backend configuration
    setBackend,
    useMockBackend,

    // Knowledge base operations
    getBase,
    createBase,
    updateBase,
    deleteBase,
    setActiveBase,

    // Item operations
    addDocument,
    addUrl,
    addNote,
    removeItem,
    setItemStatus,

    // Processing jobs
    startProcessingJob,
    updateJob,
    completeJob,

    // Search operations
    search,

    // Batch operations
    addFiles,

    // Query operations
    getItemsByStatus,
    getPendingItems,
    getProcessingItems,

    // Embedding models
    setEmbeddingModels,

    // Event system
    on,

    // Persistence
    persist,
    load,
  }
})
