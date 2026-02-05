/**
 * Knowledge Base Service
 *
 * Handles document embedding, storage, and retrieval.
 * Based on Cherry-Studio's KnowledgeService pattern.
 */

// ==================== Types ====================

export interface KnowledgeBase {
  id: string
  name: string
  description?: string
  documentCount: number
  embeddingModel: string
  createdAt: string
  updatedAt: string
}

export interface KnowledgeDocument {
  id: string
  knowledgeBaseId: string
  filename: string
  content: string
  metadata: Record<string, unknown>
  chunks: KnowledgeChunk[]
  createdAt: string
}

export interface KnowledgeChunk {
  id: string
  documentId: string
  content: string
  embedding?: number[]
  metadata: Record<string, unknown>
}

export interface KnowledgeSearchRequest {
  knowledgeBaseId: string
  query: string
  topK?: number
  threshold?: number
}

export interface KnowledgeSearchResult {
  chunk: KnowledgeChunk
  score: number
  document: {
    id: string
    filename: string
  }
}

// ==================== Knowledge Service ====================

class KnowledgeService {
  private apiBase = '/api/knowledge'

  /**
   * List all knowledge bases
   */
  async listKnowledgeBases(): Promise<KnowledgeBase[]> {
    const response = await fetch(`${this.apiBase}/bases`)
    if (!response.ok) throw new Error('Failed to list knowledge bases')
    return response.json()
  }

  /**
   * Create a new knowledge base
   */
  async createKnowledgeBase(name: string, description?: string): Promise<KnowledgeBase> {
    const response = await fetch(`${this.apiBase}/bases`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    })
    if (!response.ok) throw new Error('Failed to create knowledge base')
    return response.json()
  }

  /**
   * Delete a knowledge base
   */
  async deleteKnowledgeBase(id: string): Promise<void> {
    const response = await fetch(`${this.apiBase}/bases/${id}`, {
      method: 'DELETE',
    })
    if (!response.ok) throw new Error('Failed to delete knowledge base')
  }

  /**
   * Add document to knowledge base
   */
  async addDocument(
    knowledgeBaseId: string,
    file: File,
    _onProgress?: (progress: number) => void
  ): Promise<KnowledgeDocument> {
    const formData = new FormData()
    formData.append('file', file)

    const response = await fetch(`${this.apiBase}/bases/${knowledgeBaseId}/documents`, {
      method: 'POST',
      body: formData,
    })

    if (!response.ok) throw new Error('Failed to add document')
    return response.json()
  }

  /**
   * Search knowledge base
   */
  async search(request: KnowledgeSearchRequest): Promise<KnowledgeSearchResult[]> {
    const response = await fetch(`${this.apiBase}/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    })

    if (!response.ok) throw new Error('Failed to search knowledge base')
    return response.json()
  }

  /**
   * Format search results for RAG context
   */
  formatForRAG(results: KnowledgeSearchResult[]): string {
    return results
      .map((r, i) => `[知识库 ${i + 1}] (来源: ${r.document.filename})\n${r.chunk.content}`)
      .join('\n\n')
  }
}

export const knowledgeService = new KnowledgeService()
