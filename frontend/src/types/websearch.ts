/**
 * Web Search Type Definitions
 */

// ==================== Search Provider ====================

export type SearchProviderType =
  | 'tavily'
  | 'brave'
  | 'bing'
  | 'google'
  | 'duckduckgo'
  | 'searxng'
  | 'exa'
  | 'bocha'
  | 'perplexity'

export interface SearchProviderConfig {
  type: SearchProviderType
  name: string
  apiKey?: string
  apiHost?: string
  /** For Google Custom Search */
  searchEngineId?: string
  enabled: boolean
  /** Max results per query */
  maxResults: number
}

// ==================== Intent Analysis ====================

export interface SearchIntent {
  /** Whether web search is needed */
  needsSearch: boolean
  /** Confidence score (0-1) */
  confidence: number
  /** Reason for decision */
  reason: string
  /** Extracted search query (may differ from original) */
  searchQuery?: string
  /** Suggested search categories */
  categories?: ('general' | 'news' | 'academic' | 'code' | 'images')[]
}

export interface IntentAnalyzer {
  /** Analyze if a query needs web search */
  analyze(query: string, context?: string): Promise<SearchIntent>
}

// ==================== RAG Compression ====================

export interface RagCompressor {
  /** Compress search results for LLM context */
  compress(
    query: string,
    results: SearchResult[],
    maxTokens?: number
  ): Promise<CompressedResults>
}

export interface CompressedResults {
  /** Compressed content */
  content: string
  /** Source citations */
  citations: Citation[]
  /** Token count estimate */
  tokenCount: number
}

export interface Citation {
  /** Citation index [1], [2], etc */
  index: number
  /** Source URL */
  url: string
  /** Source title */
  title: string
}

// ==================== Search Configuration ====================

export type CompressionMode = 'none' | 'truncate' | 'rag'

export interface WebSearchConfig {
  /** Default search provider */
  defaultProvider: SearchProviderType
  /** Provider configurations */
  providers: SearchProviderConfig[]
  /** Number of results to return */
  resultCount: number
  /** Include time context in search */
  includeTime: boolean
  /** Excluded domains */
  excludeDomains: string[]
  /** Result compression mode */
  compressionMode: CompressionMode
  /** Max chars for truncation mode */
  truncateLength: number
  /** Enable intent analysis */
  enableIntentAnalysis: boolean
  /** Intent analysis confidence threshold */
  intentThreshold: number
  /** RAG compression model (for rag mode) */
  ragModel?: string
  /** Max tokens for RAG compression */
  ragMaxTokens: number
}

// ==================== Search Results ====================

export interface SearchResult {
  /** Result title */
  title: string
  /** Result URL */
  url: string
  /** Snippet/summary text */
  snippet: string
  /** Site favicon URL */
  favicon?: string
  /** Published date */
  publishedDate?: string
  /** Full content (if fetched) */
  content?: string
  /** Relevance score */
  score?: number
}

export interface SearchResponse {
  query: string
  provider: SearchProviderType
  results: SearchResult[]
  totalResults?: number
  searchTime?: number
  error?: string
  /** Intent analysis result (if enabled) */
  intent?: SearchIntent
  /** Compressed content (if compression enabled) */
  compressed?: CompressedResults
}

// ==================== Search Request ====================

export interface SearchRequest {
  query: string
  provider?: SearchProviderType
  count?: number
  includeDomains?: string[]
  excludeDomains?: string[]
  /** Skip intent analysis for this request */
  skipIntentAnalysis?: boolean
  /** Force search even if intent says no */
  forceSearch?: boolean
  /** Search category */
  category?: 'general' | 'news' | 'academic' | 'code' | 'images'
}

// ==================== Default Configuration ====================

export const DEFAULT_SEARCH_CONFIG: WebSearchConfig = {
  defaultProvider: 'tavily',
  providers: [
    {
      type: 'tavily',
      name: 'Tavily',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'brave',
      name: 'Brave Search',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'bing',
      name: 'Bing',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'google',
      name: 'Google',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'duckduckgo',
      name: 'DuckDuckGo',
      enabled: true,
      maxResults: 5,
    },
    {
      type: 'searxng',
      name: 'SearXNG',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'exa',
      name: 'Exa',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'bocha',
      name: 'Bocha',
      enabled: false,
      maxResults: 5,
    },
    {
      type: 'perplexity',
      name: 'Perplexity',
      enabled: false,
      maxResults: 5,
    },
  ],
  resultCount: 5,
  includeTime: true,
  excludeDomains: [],
  compressionMode: 'none',
  truncateLength: 4000,
  enableIntentAnalysis: false,
  intentThreshold: 0.7,
  ragMaxTokens: 2000,
}

// ==================== Provider Info ====================

export const SEARCH_PROVIDER_INFO: Record<SearchProviderType, {
  name: string
  description: string
  apiKeyRequired: boolean
  helpUrl: string
}> = {
  tavily: {
    name: 'Tavily',
    description: 'AI-optimized search API, best quality results',
    apiKeyRequired: true,
    helpUrl: 'https://tavily.com/',
  },
  brave: {
    name: 'Brave Search',
    description: 'Privacy-focused search with API access',
    apiKeyRequired: true,
    helpUrl: 'https://brave.com/search/api/',
  },
  bing: {
    name: 'Bing',
    description: 'Microsoft Bing search API',
    apiKeyRequired: true,
    helpUrl: 'https://www.microsoft.com/en-us/bing/apis/bing-web-search-api',
  },
  google: {
    name: 'Google',
    description: 'Google Custom Search API',
    apiKeyRequired: true,
    helpUrl: 'https://developers.google.com/custom-search',
  },
  duckduckgo: {
    name: 'DuckDuckGo',
    description: 'Privacy-focused, no API key needed',
    apiKeyRequired: false,
    helpUrl: 'https://duckduckgo.com/',
  },
  searxng: {
    name: 'SearXNG',
    description: 'Self-hosted meta search engine',
    apiKeyRequired: false,
    helpUrl: 'https://docs.searxng.org/',
  },
  exa: {
    name: 'Exa',
    description: 'AI-native semantic search engine',
    apiKeyRequired: true,
    helpUrl: 'https://exa.ai/',
  },
  bocha: {
    name: 'Bocha',
    description: 'Chinese search API service',
    apiKeyRequired: true,
    helpUrl: 'https://open.bochaai.com/',
  },
  perplexity: {
    name: 'Perplexity',
    description: 'AI-powered search with real-time data',
    apiKeyRequired: true,
    helpUrl: 'https://docs.perplexity.ai/',
  },
}
