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
  /** Whether Graph RAG (knowledge graph enhanced retrieval) is enabled */
  enableGraphRag: boolean
  /** Items in this knowledge base */
  items: KnowledgeItem[]
  /** Total document count */
  documentCount: number
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt: string
}

// ==================== RAG Types ====================

/**
 * Reranking strategy for search results
 */
export type RerankStrategy = 'none' | 'bge-reranker' | 'cohere' | 'cross-encoder'

/**
 * RAG search result
 */
export interface RAGResult {
  /** Matched text chunk */
  content: string
  /** Similarity score */
  score: number
  /** Reranked score (if reranking applied) */
  rerankScore?: number
  /** Source item ID */
  itemId: string
  /** Source filename or URL */
  source: string
  /** Page number (for documents) */
  page?: number
  /** Chunk index */
  chunkIndex?: number
  /** Metadata from document */
  metadata?: Record<string, unknown>
}

/**
 * RAG search request
 */
export interface RAGSearchRequest {
  /** Query text */
  query: string
  /** Knowledge base IDs to search */
  baseIds: string[]
  /** Override top-K */
  topK?: number
  /** Override threshold */
  threshold?: number
  /** Reranking strategy */
  rerank?: RerankStrategy
  /** Number of initial candidates before reranking */
  candidateCount?: number
  /** Include metadata in results */
  includeMetadata?: boolean
}

/**
 * RAG search response
 */
export interface RAGSearchResponse {
  results: RAGResult[]
  totalMatches: number
  searchTime: number
  rerankTime?: number
}

// ==================== Embedding Types ====================

export interface EmbeddingModel {
  id: string
  name: string
  providerId: string
  dimensions: number
  maxTokens: number
  description?: string
}

export interface EmbeddingRequest {
  texts: string[]
  model: string
}

export interface EmbeddingResponse {
  embeddings: number[][]
  model: string
  usage: {
    totalTokens: number
  }
}

// ==================== Backend Integration ====================

/**
 * Backend knowledge service interface
 */
export interface KnowledgeBackend {
  // Knowledge base operations
  createBase(data: Partial<KnowledgeBase>): Promise<KnowledgeBase>
  updateBase(baseId: string, data: Partial<KnowledgeBase>): Promise<void>
  deleteBase(baseId: string): Promise<void>
  listBases(): Promise<KnowledgeBase[]>
  getBase(baseId: string): Promise<KnowledgeBase | null>

  // Document operations
  addDocument(baseId: string, file: File): Promise<KnowledgeItem>
  addUrl(baseId: string, url: string): Promise<KnowledgeItem>
  removeDocument(baseId: string, itemId: string): Promise<void>
  getDocumentStatus(baseId: string, itemId: string): Promise<ProcessingStatus>

  // Search operations
  search(request: RAGSearchRequest): Promise<RAGSearchResponse>

  // Embedding operations
  embed(request: EmbeddingRequest): Promise<EmbeddingResponse>
}

/**
 * Processing job status
 */
export interface ProcessingJob {
  id: string
  baseId: string
  itemId: string
  status: ProcessingStatus
  progress: number
  currentStep: string
  error?: string
  startedAt: number
  completedAt?: number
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

// ==================== File Type Support ====================

export const SUPPORTED_FILE_TYPES = {
  document: ['.pdf', '.docx', '.doc', '.txt', '.md', '.rtf', '.epub'],
  code: ['.py', '.js', '.ts', '.java', '.cpp', '.c', '.go', '.rs', '.rb'],
  data: ['.csv', '.json', '.yaml', '.yml', '.xml'],
  other: ['.log', '.html', '.htm'],
}

export const ALL_SUPPORTED_EXTENSIONS = Object.values(SUPPORTED_FILE_TYPES).flat()

export function isSupportedFile(filename: string): boolean {
  const ext = '.' + filename.split('.').pop()?.toLowerCase()
  return ALL_SUPPORTED_EXTENSIONS.includes(ext)
}
