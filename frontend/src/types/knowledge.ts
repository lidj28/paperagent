/**
 * Knowledge Base Type Definitions
 */

// ==================== Knowledge Base Types ====================

export type KnowledgeItemType = 'file' | 'url' | 'note' | 'directory'

export type ProcessingStatus = 'pending' | 'processing' | 'completed' | 'failed'

/**
 * A single item in a knowledge base
 */
export interface KnowledgeItem {
  id: string
  /** Parent knowledge base ID */
  baseId: string
  /** Item type */
  type: KnowledgeItemType
  /** Content: file path, URL, or note text */
  content: string
  /** Original filename (for files) */
  filename?: string
  /** File size in bytes */
  fileSize?: number
  /** MIME type */
  mimeType?: string
  /** Processing status */
  status: ProcessingStatus
  canResume?: boolean
  /** Processing progress 0-100 */
  progress?: number
  /** Error message if failed */
  error?: string
  /** Number of chunks created */
  chunkCount?: number
  /** Retry count */
  retryCount?: number
  /** Created timestamp */
  createdAt: number
  /** Updated timestamp */
  updatedAt: number
  /** Last incremental update stats */
  lastIncremental?: { added: number; removed: number; unchanged: number }
}

/**
 * Knowledge base configuration
 */
export interface KnowledgeBase {
  id: string
  /** Display name */
  name: string
  /** Description */
  description?: string
  /** Embedding model ID */
  embeddingModelId: string
  /** Embedding provider ID */
  embeddingProviderId: string
  embeddingBaseUrl?: string
  embeddingApiKey?: string
  embeddingApiKeyConfigured?: boolean
  /** Vector dimensions */
  dimensions?: number
  /** Chunk size in characters */
  chunkSize: number
  /** Overlap between chunks */
  chunkOverlap: number
  /** Chunking method */
  chunkMethod: string
  /** Top-K results for retrieval */
  topK: number
  /** Similarity threshold (0-1) */
  threshold: number
  /** Semantic search weight (0-1) */
  semanticWeight: number
  /** Keyword search weight (0-1) */
  keywordWeight: number
  /** Rerank strategy */
  rerankStrategy: string
  /** Reranker model ID */
  rerankerModelId: string
  /** Reranker provider ID */
  rerankerProviderId: string
  /** Reranker API base URL */
  rerankerBaseUrl: string
  /** Reranker API key */
  rerankerApiKey: string
  rerankerApiKeyConfigured?: boolean
  /** Whether LLM query rewriting is enabled */
  queryRewriteEnabled: boolean
  /** Vector index type: flat, hnsw, auto */
  indexType: string
  /** Vector backend: faiss or qdrant */
  vectorBackend: string
  /** Qdrant server URL (empty = embedded mode) */
  qdrantUrl: string
  /** Qdrant API key */
  qdrantApiKey: string
  qdrantApiKeyConfigured?: boolean
  /** Items in this knowledge base */
  items: KnowledgeItem[]
  /** Total document count */
  documentCount: number
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt: string
}

// ==================== Default Configuration ====================

export const DEFAULT_KNOWLEDGE_CONFIG = {
  chunkSize: 500,
  chunkOverlap: 50,
  topK: 5,
  threshold: 0.5,
  semanticWeight: 0.7,
  keywordWeight: 0.3,
}
