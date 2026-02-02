/**
 * Web Search Service
 *
 * Multi-provider web search with RAG compression.
 * Based on Cherry-Studio's WebSearchService pattern.
 */

// ==================== Types ====================

export type WebSearchProvider =
  | 'tavily'
  | 'serper'
  | 'bing'
  | 'google'
  | 'duckduckgo'
  | 'searxng'
  | 'exa'
  | 'bocha'
  | 'firecrawl'

export interface WebSearchConfig {
  provider: WebSearchProvider
  apiKey?: string
  apiHost?: string
  maxResults?: number
  searchDepth?: 'basic' | 'advanced'
}

export interface WebSearchRequest {
  query: string
  config: WebSearchConfig
  signal?: AbortSignal
}

export interface WebSearchResult {
  title: string
  url: string
  snippet: string
  content?: string
  publishedDate?: string
  favicon?: string
  score?: number
}

export interface WebSearchResponse {
  results: WebSearchResult[]
  query: string
  provider: WebSearchProvider
  duration: number
}

// ==================== Provider Configurations ====================

export const SEARCH_PROVIDER_CONFIGS: Record<WebSearchProvider, {
  name: string
  apiKeyRequired: boolean
  defaultHost?: string
  helpUrl: string
}> = {
  tavily: {
    name: 'Tavily',
    apiKeyRequired: true,
    defaultHost: 'https://api.tavily.com',
    helpUrl: 'https://tavily.com',
  },
  serper: {
    name: 'Serper',
    apiKeyRequired: true,
    defaultHost: 'https://google.serper.dev',
    helpUrl: 'https://serper.dev',
  },
  bing: {
    name: 'Bing Search',
    apiKeyRequired: true,
    defaultHost: 'https://api.bing.microsoft.com',
    helpUrl: 'https://www.microsoft.com/en-us/bing/apis/bing-web-search-api',
  },
  google: {
    name: 'Google Custom Search',
    apiKeyRequired: true,
    helpUrl: 'https://developers.google.com/custom-search',
  },
  duckduckgo: {
    name: 'DuckDuckGo',
    apiKeyRequired: false,
    helpUrl: 'https://duckduckgo.com',
  },
  searxng: {
    name: 'SearXNG',
    apiKeyRequired: false,
    helpUrl: 'https://docs.searxng.org',
  },
  exa: {
    name: 'Exa',
    apiKeyRequired: true,
    defaultHost: 'https://api.exa.ai',
    helpUrl: 'https://exa.ai',
  },
  bocha: {
    name: 'Bocha',
    apiKeyRequired: true,
    helpUrl: 'https://bocha.io',
  },
  firecrawl: {
    name: 'Firecrawl',
    apiKeyRequired: true,
    defaultHost: 'https://api.firecrawl.dev',
    helpUrl: 'https://firecrawl.dev',
  },
}

// ==================== Web Search Service ====================

class WebSearchService {
  private apiKeys: Map<WebSearchProvider, string> = new Map()

  /**
   * Set API key for a provider
   */
  setApiKey(provider: WebSearchProvider, apiKey: string): void {
    this.apiKeys.set(provider, apiKey)
  }

  /**
   * Perform web search
   */
  async search(request: WebSearchRequest): Promise<WebSearchResponse> {
    const startTime = Date.now()
    const { query, config, signal } = request

    // Get API key
    const apiKey = config.apiKey || this.apiKeys.get(config.provider)
    const providerConfig = SEARCH_PROVIDER_CONFIGS[config.provider]

    if (providerConfig.apiKeyRequired && !apiKey) {
      throw new Error(`API key required for ${providerConfig.name}`)
    }

    // Perform search based on provider
    let results: WebSearchResult[]

    switch (config.provider) {
      case 'tavily':
        results = await this.searchTavily(query, apiKey!, config, signal)
        break
      case 'serper':
        results = await this.searchSerper(query, apiKey!, config, signal)
        break
      case 'duckduckgo':
        results = await this.searchDuckDuckGo(query, config, signal)
        break
      default:
        throw new Error(`Provider ${config.provider} not implemented`)
    }

    return {
      results,
      query,
      provider: config.provider,
      duration: Date.now() - startTime,
    }
  }

  /**
   * Search using Tavily API
   */
  private async searchTavily(
    query: string,
    apiKey: string,
    config: WebSearchConfig,
    signal?: AbortSignal
  ): Promise<WebSearchResult[]> {
    const host = config.apiHost || SEARCH_PROVIDER_CONFIGS.tavily.defaultHost
    const response = await fetch(`${host}/search`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        api_key: apiKey,
        query,
        search_depth: config.searchDepth || 'basic',
        max_results: config.maxResults || 5,
        include_answer: false,
        include_raw_content: false,
      }),
      signal,
    })

    if (!response.ok) {
      throw new Error(`Tavily search failed: ${response.status}`)
    }

    const data = await response.json()
    return data.results.map((r: any) => ({
      title: r.title,
      url: r.url,
      snippet: r.content,
      score: r.score,
    }))
  }

  /**
   * Search using Serper API
   */
  private async searchSerper(
    query: string,
    apiKey: string,
    config: WebSearchConfig,
    signal?: AbortSignal
  ): Promise<WebSearchResult[]> {
    const host = config.apiHost || SEARCH_PROVIDER_CONFIGS.serper.defaultHost
    const response = await fetch(`${host}/search`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-API-KEY': apiKey,
      },
      body: JSON.stringify({
        q: query,
        num: config.maxResults || 5,
      }),
      signal,
    })

    if (!response.ok) {
      throw new Error(`Serper search failed: ${response.status}`)
    }

    const data = await response.json()
    return (data.organic || []).map((r: any) => ({
      title: r.title,
      url: r.link,
      snippet: r.snippet,
    }))
  }

  /**
   * Search using DuckDuckGo (no API key required)
   */
  private async searchDuckDuckGo(
    query: string,
    config: WebSearchConfig,
    signal?: AbortSignal
  ): Promise<WebSearchResult[]> {
    // DuckDuckGo doesn't have a public API, so we use the instant answer API
    // For full search, you'd need to use a proxy or scraping service
    const response = await fetch(
      `https://api.duckduckgo.com/?q=${encodeURIComponent(query)}&format=json&no_html=1`,
      { signal }
    )

    if (!response.ok) {
      throw new Error(`DuckDuckGo search failed: ${response.status}`)
    }

    const data = await response.json()
    const results: WebSearchResult[] = []

    // Add related topics
    if (data.RelatedTopics) {
      for (const topic of data.RelatedTopics.slice(0, config.maxResults || 5)) {
        if (topic.FirstURL) {
          results.push({
            title: topic.Text?.split(' - ')[0] || topic.FirstURL,
            url: topic.FirstURL,
            snippet: topic.Text || '',
          })
        }
      }
    }

    return results
  }

  /**
   * Compress search results for RAG
   */
  compressForRAG(results: WebSearchResult[], maxLength: number = 4000): string {
    let compressed = ''
    let currentLength = 0

    for (let i = 0; i < results.length; i++) {
      const result = results[i]
      const entry = `[${i + 1}] ${result.title}\n${result.snippet}\nSource: ${result.url}\n\n`

      if (currentLength + entry.length > maxLength) {
        break
      }

      compressed += entry
      currentLength += entry.length
    }

    return compressed.trim()
  }

  /**
   * Format results as citations
   */
  formatAsCitations(results: WebSearchResult[]): string {
    return results
      .map((r, i) => `[${i + 1}] ${r.title} - ${r.url}`)
      .join('\n')
  }
}

// ==================== Singleton Export ====================

export const webSearchService = new WebSearchService()
