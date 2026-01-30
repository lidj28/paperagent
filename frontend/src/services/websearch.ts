/**
 * Enhanced Web Search Service
 * Multi-provider web search with intent analysis and RAG compression
 * Aligned with Cherry-Studio's web search architecture
 */

import type {
  SearchProviderType,
  SearchRequest,
  SearchResponse,
  SearchResult,
  WebSearchConfig,
  SearchIntent,
  IntentAnalyzer,
  RagCompressor,
  CompressedResults,
  Citation,
} from '@/types/websearch'
import { DEFAULT_SEARCH_CONFIG } from '@/types/websearch'

// ==================== Search Provider Implementations ====================

/**
 * DuckDuckGo search (no API key required)
 */
async function searchDuckDuckGo(
  query: string,
  count: number
): Promise<SearchResult[]> {
  const url = `https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`

  try {
    const response = await fetch(url, {
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
      },
    })

    if (!response.ok) {
      throw new Error(`DuckDuckGo search failed: ${response.status}`)
    }

    const html = await response.text()
    return parseDuckDuckGoResults(html, count)
  } catch (error) {
    console.error('DuckDuckGo search error:', error)
    throw error
  }
}

function parseDuckDuckGoResults(html: string, count: number): SearchResult[] {
  const results: SearchResult[] = []

  // Simple regex parsing for DuckDuckGo HTML results
  const resultRegex = /<a class="result__a" href="([^"]+)"[^>]*>([^<]+)<\/a>[\s\S]*?<a class="result__snippet"[^>]*>([\s\S]*?)<\/a>/g

  let match
  while ((match = resultRegex.exec(html)) !== null && results.length < count) {
    const [, url, title, snippet] = match
    results.push({
      title: decodeHtmlEntities(title.trim()),
      url: url,
      snippet: decodeHtmlEntities(snippet.replace(/<[^>]+>/g, '').trim()),
    })
  }

  return results
}

/**
 * Brave Search API
 */
async function searchBrave(
  query: string,
  count: number,
  apiKey: string
): Promise<SearchResult[]> {
  const url = `https://api.search.brave.com/res/v1/web/search?q=${encodeURIComponent(query)}&count=${count}`

  const response = await fetch(url, {
    headers: {
      'Accept': 'application/json',
      'X-Subscription-Token': apiKey,
    },
  })

  if (!response.ok) {
    throw new Error(`Brave search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.web?.results || []).map((r: any) => ({
    title: r.title,
    url: r.url,
    snippet: r.description,
    favicon: r.profile?.img,
    publishedDate: r.age,
  }))
}

/**
 * Tavily Search API
 */
async function searchTavily(
  query: string,
  count: number,
  apiKey: string
): Promise<SearchResult[]> {
  const response = await fetch('https://api.tavily.com/search', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      api_key: apiKey,
      query,
      max_results: count,
      include_answer: false,
    }),
  })

  if (!response.ok) {
    throw new Error(`Tavily search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.results || []).map((r: any) => ({
    title: r.title,
    url: r.url,
    snippet: r.content,
    score: r.score,
  }))
}

/**
 * SearXNG (self-hosted)
 */
async function searchSearXNG(
  query: string,
  count: number,
  endpoint: string
): Promise<SearchResult[]> {
  const url = `${endpoint}/search?q=${encodeURIComponent(query)}&format=json&pageno=1`

  const response = await fetch(url)

  if (!response.ok) {
    throw new Error(`SearXNG search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.results || []).slice(0, count).map((r: any) => ({
    title: r.title,
    url: r.url,
    snippet: r.content,
    publishedDate: r.publishedDate,
  }))
}

/**
 * Bing Web Search API
 */
async function searchBing(
  query: string,
  count: number,
  apiKey: string,
  apiHost?: string
): Promise<SearchResult[]> {
  const endpoint = apiHost || 'https://api.bing.microsoft.com/v7.0/search'
  const url = `${endpoint}?q=${encodeURIComponent(query)}&count=${count}&mkt=en-US`

  const response = await fetch(url, {
    headers: {
      'Ocp-Apim-Subscription-Key': apiKey,
    },
  })

  if (!response.ok) {
    throw new Error(`Bing search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.webPages?.value || []).map((r: any) => ({
    title: r.name,
    url: r.url,
    snippet: r.snippet,
    publishedDate: r.datePublishedDisplayText,
  }))
}

/**
 * Google Custom Search API
 */
async function searchGoogle(
  query: string,
  count: number,
  apiKey: string,
  searchEngineId: string
): Promise<SearchResult[]> {
  const url = `https://www.googleapis.com/customsearch/v1?key=${apiKey}&cx=${searchEngineId}&q=${encodeURIComponent(query)}&num=${Math.min(count, 10)}`

  const response = await fetch(url)

  if (!response.ok) {
    throw new Error(`Google search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.items || []).map((r: any) => ({
    title: r.title,
    url: r.link,
    snippet: r.snippet,
    favicon: r.pagemap?.cse_thumbnail?.[0]?.src,
  }))
}

/**
 * Exa AI Search API
 */
async function searchExa(
  query: string,
  count: number,
  apiKey: string
): Promise<SearchResult[]> {
  const response = await fetch('https://api.exa.ai/search', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-api-key': apiKey,
    },
    body: JSON.stringify({
      query,
      numResults: count,
      useAutoprompt: true,
      type: 'neural',
    }),
  })

  if (!response.ok) {
    throw new Error(`Exa search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.results || []).map((r: any) => ({
    title: r.title,
    url: r.url,
    snippet: r.text?.slice(0, 500) || '',
    publishedDate: r.publishedDate,
    score: r.score,
  }))
}

/**
 * Bocha Search API (Chinese)
 */
async function searchBocha(
  query: string,
  count: number,
  apiKey: string
): Promise<SearchResult[]> {
  const response = await fetch('https://api.bochaai.com/v1/web-search', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      query,
      count,
      summary: false,
    }),
  })

  if (!response.ok) {
    throw new Error(`Bocha search failed: ${response.status}`)
  }

  const data = await response.json()

  return (data.data?.webPages?.value || []).map((r: any) => ({
    title: r.name,
    url: r.url,
    snippet: r.snippet,
    favicon: r.thumbnailUrl,
  }))
}

/**
 * Perplexity Search (via Sonar API)
 */
async function searchPerplexity(
  query: string,
  count: number,
  apiKey: string
): Promise<SearchResult[]> {
  // Perplexity uses a chat-like API that returns citations
  const response = await fetch('https://api.perplexity.ai/chat/completions', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model: 'sonar',
      messages: [
        {
          role: 'user',
          content: query,
        },
      ],
      max_tokens: 1024,
      return_citations: true,
    }),
  })

  if (!response.ok) {
    throw new Error(`Perplexity search failed: ${response.status}`)
  }

  const data = await response.json()

  // Extract citations from response
  const citations = data.citations || []
  return citations.slice(0, count).map((url: string, i: number) => ({
    title: `Result ${i + 1}`,
    url,
    snippet: '',
  }))
}

// ==================== Intent Analysis ====================

/**
 * Rule-based intent analyzer (no LLM required)
 */
export class RuleBasedIntentAnalyzer implements IntentAnalyzer {
  private searchIndicators = [
    /最新|latest|recent|current|today|现在/i,
    /是什么|what is|who is|how to|为什么|why/i,
    /搜索|search|find|查找|查询/i,
    /新闻|news|headlines/i,
    /价格|price|cost|多少钱/i,
    /天气|weather/i,
    /股票|stock|market/i,
    /\d{4}年|\d{4}/i, // Year references
  ]

  private noSearchIndicators = [
    /翻译|translate|转换|convert/i,
    /解释|explain|说明/i,
    /写|write|生成|generate/i,
    /计算|calculate|算/i,
    /代码|code|编程|programming/i,
    /你好|hello|hi|hey/i,
    /谢谢|thank/i,
  ]

  async analyze(query: string, _context?: string): Promise<SearchIntent> {
    const lowerQuery = query.toLowerCase()

    // Check for strong no-search indicators
    for (const pattern of this.noSearchIndicators) {
      if (pattern.test(query)) {
        return {
          needsSearch: false,
          confidence: 0.8,
          reason: 'Query appears to be a generation/translation task',
        }
      }
    }

    // Check for search indicators
    for (const pattern of this.searchIndicators) {
      if (pattern.test(query)) {
        return {
          needsSearch: true,
          confidence: 0.85,
          reason: 'Query contains search-related keywords',
          searchQuery: query,
          categories: this.detectCategories(lowerQuery),
        }
      }
    }

    // Check for question patterns
    if (/[?？]$/.test(query) || /^(what|who|when|where|why|how|是|有|能)/i.test(query)) {
      return {
        needsSearch: true,
        confidence: 0.6,
        reason: 'Query is a question that may need factual information',
        searchQuery: query,
        categories: ['general'],
      }
    }

    // Default: probably doesn't need search
    return {
      needsSearch: false,
      confidence: 0.5,
      reason: 'No clear search intent detected',
    }
  }

  private detectCategories(query: string): ('general' | 'news' | 'academic' | 'code' | 'images')[] {
    const categories: ('general' | 'news' | 'academic' | 'code' | 'images')[] = []

    if (/news|新闻|头条/.test(query)) categories.push('news')
    if (/paper|论文|research|study|academic/.test(query)) categories.push('academic')
    if (/code|代码|github|编程/.test(query)) categories.push('code')
    if (/image|图片|photo|picture/.test(query)) categories.push('images')

    return categories.length > 0 ? categories : ['general']
  }
}

/**
 * LLM-based intent analyzer
 */
export class LLMIntentAnalyzer implements IntentAnalyzer {
  constructor(
    private llmCall: (prompt: string) => Promise<string>
  ) {}

  async analyze(query: string, context?: string): Promise<SearchIntent> {
    const prompt = `Analyze if the following query needs a web search to answer properly.

Query: "${query}"
${context ? `Context: ${context}` : ''}

Respond in JSON format:
{
  "needsSearch": true/false,
  "confidence": 0.0-1.0,
  "reason": "brief explanation",
  "searchQuery": "optimized search query if needed",
  "categories": ["general", "news", "academic", "code", "images"]
}

Only output the JSON, no other text.`

    try {
      const response = await this.llmCall(prompt)
      const json = JSON.parse(response.trim())
      return {
        needsSearch: Boolean(json.needsSearch),
        confidence: Number(json.confidence) || 0.5,
        reason: String(json.reason || ''),
        searchQuery: json.searchQuery,
        categories: json.categories,
      }
    } catch {
      // Fallback to rule-based
      const fallback = new RuleBasedIntentAnalyzer()
      return fallback.analyze(query, context)
    }
  }
}

// ==================== RAG Compression ====================

/**
 * Simple truncation compressor
 */
export class TruncateCompressor implements RagCompressor {
  constructor(private maxLength: number = 4000) {}

  async compress(
    _query: string,
    results: SearchResult[],
    _maxTokens?: number
  ): Promise<CompressedResults> {
    const citations: Citation[] = []
    let content = ''

    for (let i = 0; i < results.length; i++) {
      const result = results[i]
      citations.push({
        index: i + 1,
        url: result.url,
        title: result.title,
      })

      const snippet = `[${i + 1}] ${result.title}\n${result.snippet}\n\n`
      if (content.length + snippet.length <= this.maxLength) {
        content += snippet
      }
    }

    return {
      content: content.trim(),
      citations,
      tokenCount: Math.ceil(content.length / 4), // Rough estimate
    }
  }
}

/**
 * LLM-based RAG compressor
 */
export class LLMRagCompressor implements RagCompressor {
  constructor(
    private llmCall: (prompt: string) => Promise<string>,
    private maxTokens: number = 2000
  ) {}

  async compress(
    query: string,
    results: SearchResult[],
    maxTokens?: number
  ): Promise<CompressedResults> {
    const targetTokens = maxTokens || this.maxTokens
    const citations: Citation[] = results.map((r, i) => ({
      index: i + 1,
      url: r.url,
      title: r.title,
    }))

    // Build source text
    const sources = results.map((r, i) =>
      `[${i + 1}] ${r.title}\nURL: ${r.url}\n${r.snippet || r.content || ''}`
    ).join('\n\n')

    const prompt = `Given the following web search results for the query "${query}", extract and synthesize the most relevant information.
Include citation markers like [1], [2] when referencing sources.
Keep the response under ${targetTokens} tokens.

Sources:
${sources}

Synthesized information:`

    try {
      const response = await this.llmCall(prompt)
      return {
        content: response.trim(),
        citations,
        tokenCount: Math.ceil(response.length / 4),
      }
    } catch {
      // Fallback to truncation
      const fallback = new TruncateCompressor(targetTokens * 4)
      return fallback.compress(query, results)
    }
  }
}

// ==================== Main Search Service ====================

export class WebSearchService {
  private config: WebSearchConfig
  private intentAnalyzer: IntentAnalyzer
  private ragCompressor: RagCompressor | null = null
  private eventListeners: Map<string, Set<(data: any) => void>> = new Map()

  constructor(config: Partial<WebSearchConfig> = {}) {
    this.config = { ...DEFAULT_SEARCH_CONFIG, ...config }
    this.intentAnalyzer = new RuleBasedIntentAnalyzer()
  }

  /**
   * Update configuration
   */
  setConfig(config: Partial<WebSearchConfig>): void {
    this.config = { ...this.config, ...config }
  }

  /**
   * Get current configuration
   */
  getConfig(): WebSearchConfig {
    return { ...this.config }
  }

  /**
   * Set custom intent analyzer
   */
  setIntentAnalyzer(analyzer: IntentAnalyzer): void {
    this.intentAnalyzer = analyzer
  }

  /**
   * Set RAG compressor
   */
  setRagCompressor(compressor: RagCompressor): void {
    this.ragCompressor = compressor
  }

  /**
   * Analyze search intent
   */
  async analyzeIntent(query: string, context?: string): Promise<SearchIntent> {
    return this.intentAnalyzer.analyze(query, context)
  }

  /**
   * Perform a web search
   */
  async search(request: SearchRequest): Promise<SearchResponse> {
    const startTime = Date.now()
    const provider = request.provider || this.config.defaultProvider
    const count = request.count || this.config.resultCount

    // Intent analysis (if enabled)
    let intent: SearchIntent | undefined
    if (this.config.enableIntentAnalysis && !request.skipIntentAnalysis) {
      intent = await this.analyzeIntent(request.query)
      this.emit('intent:analyzed', intent)

      // Skip search if intent says no and not forced
      if (!intent.needsSearch && !request.forceSearch && intent.confidence >= this.config.intentThreshold) {
        return {
          query: request.query,
          provider,
          results: [],
          searchTime: Date.now() - startTime,
          intent,
        }
      }
    }

    try {
      // Use optimized query from intent analysis if available
      const searchQuery = intent?.searchQuery || request.query

      this.emit('search:start', { query: searchQuery, provider })

      let results = await this.executeSearch(provider, searchQuery, count, request.category)

      // Apply domain filters
      results = this.applyDomainFilters(results, request)

      // Apply compression
      let compressed: CompressedResults | undefined
      if (this.config.compressionMode === 'truncate') {
        const compressor = new TruncateCompressor(this.config.truncateLength)
        compressed = await compressor.compress(searchQuery, results)
      } else if (this.config.compressionMode === 'rag' && this.ragCompressor) {
        compressed = await this.ragCompressor.compress(searchQuery, results, this.config.ragMaxTokens)
      }

      const response: SearchResponse = {
        query: request.query,
        provider,
        results,
        searchTime: Date.now() - startTime,
        intent,
        compressed,
      }

      this.emit('search:complete', response)
      return response
    } catch (error) {
      const errorResponse: SearchResponse = {
        query: request.query,
        provider,
        results: [],
        searchTime: Date.now() - startTime,
        error: error instanceof Error ? error.message : 'Search failed',
        intent,
      }

      this.emit('search:error', { error, response: errorResponse })
      return errorResponse
    }
  }

  /**
   * Execute search with specific provider
   */
  private async executeSearch(
    provider: SearchProviderType,
    query: string,
    count: number,
    _category?: string
  ): Promise<SearchResult[]> {
    const providerConfig = this.config.providers.find((p) => p.type === provider)

    switch (provider) {
      case 'duckduckgo':
        return searchDuckDuckGo(query, count)

      case 'brave':
        if (!providerConfig?.apiKey) {
          throw new Error('Brave API key not configured')
        }
        return searchBrave(query, count, providerConfig.apiKey)

      case 'tavily':
        if (!providerConfig?.apiKey) {
          throw new Error('Tavily API key not configured')
        }
        return searchTavily(query, count, providerConfig.apiKey)

      case 'searxng':
        if (!providerConfig?.apiHost) {
          throw new Error('SearXNG endpoint not configured')
        }
        return searchSearXNG(query, count, providerConfig.apiHost)

      case 'bing':
        if (!providerConfig?.apiKey) {
          throw new Error('Bing API key not configured')
        }
        return searchBing(query, count, providerConfig.apiKey, providerConfig.apiHost)

      case 'google':
        if (!providerConfig?.apiKey || !providerConfig?.searchEngineId) {
          throw new Error('Google API key and Search Engine ID required')
        }
        return searchGoogle(query, count, providerConfig.apiKey, providerConfig.searchEngineId)

      case 'exa':
        if (!providerConfig?.apiKey) {
          throw new Error('Exa API key not configured')
        }
        return searchExa(query, count, providerConfig.apiKey)

      case 'bocha':
        if (!providerConfig?.apiKey) {
          throw new Error('Bocha API key not configured')
        }
        return searchBocha(query, count, providerConfig.apiKey)

      case 'perplexity':
        if (!providerConfig?.apiKey) {
          throw new Error('Perplexity API key not configured')
        }
        return searchPerplexity(query, count, providerConfig.apiKey)

      default:
        throw new Error(`Unsupported search provider: ${provider}`)
    }
  }

  /**
   * Apply domain filters to results
   */
  private applyDomainFilters(
    results: SearchResult[],
    request: SearchRequest
  ): SearchResult[] {
    let filtered = results

    // Exclude domains
    const excluded = new Set([
      ...(request.excludeDomains || []),
      ...this.config.excludeDomains,
    ])

    if (excluded.size > 0) {
      filtered = filtered.filter((r) => {
        try {
          const domain = new URL(r.url).hostname
          return !excluded.has(domain)
        } catch {
          return true
        }
      })
    }

    // Include only specific domains
    if (request.includeDomains?.length) {
      const included = new Set(request.includeDomains)
      filtered = filtered.filter((r) => {
        try {
          const domain = new URL(r.url).hostname
          return included.has(domain)
        } catch {
          return false
        }
      })
    }

    return filtered
  }

  // ==================== Event System ====================

  on(event: string, handler: (data: any) => void): () => void {
    if (!this.eventListeners.has(event)) {
      this.eventListeners.set(event, new Set())
    }
    this.eventListeners.get(event)!.add(handler)

    return () => {
      this.eventListeners.get(event)?.delete(handler)
    }
  }

  private emit(event: string, data: any): void {
    this.eventListeners.get(event)?.forEach(handler => handler(data))
  }
}

// ==================== Helper Functions ====================

function decodeHtmlEntities(text: string): string {
  const entities: Record<string, string> = {
    '&amp;': '&',
    '&lt;': '<',
    '&gt;': '>',
    '&quot;': '"',
    '&#39;': "'",
    '&nbsp;': ' ',
  }
  return text.replace(/&[^;]+;/g, (entity) => entities[entity] || entity)
}

/**
 * Format search results for LLM context
 */
export function formatResultsForLLM(
  results: SearchResult[],
  options: {
    includeFull?: boolean
    maxLength?: number
  } = {}
): string {
  const { includeFull = false, maxLength = 4000 } = options

  let output = ''
  for (let i = 0; i < results.length; i++) {
    const r = results[i]
    const content = includeFull && r.content ? r.content : r.snippet
    const entry = `[${i + 1}] ${r.title}\nURL: ${r.url}\n${content}\n\n`

    if (output.length + entry.length > maxLength) break
    output += entry
  }

  return output.trim()
}

/**
 * Extract citation references from text
 */
export function extractCitations(text: string): number[] {
  const matches = text.matchAll(/\[(\d+)\]/g)
  return [...new Set([...matches].map(m => parseInt(m[1], 10)))]
}

// ==================== Singleton Instance ====================

let searchServiceInstance: WebSearchService | null = null

export function getWebSearchService(config?: Partial<WebSearchConfig>): WebSearchService {
  if (!searchServiceInstance) {
    searchServiceInstance = new WebSearchService(config)
  } else if (config) {
    searchServiceInstance.setConfig(config)
  }
  return searchServiceInstance
}

export function resetWebSearchService(): void {
  searchServiceInstance = null
}
