/**
 * Web Search API - 联网搜索配置与测试
 */
import api from './client'

// ==================== Types ====================

export interface WebSearchConfig {
  provider: 'auto' | 'tavily' | 'brave' | 'bing' | 'duckduckgo'
  api_keys: Record<string, string>
  max_results: number
  fetch_url_enabled: boolean
  /** open = 公网默认放行（仅拦黑名单）；whitelist = 严格模式 */
  domain_policy: 'open' | 'whitelist'
  custom_whitelist: string[]
  domain_blacklist: string[]
}

export interface WebSearchProviderMeta {
  id: string
  name: string
  requiresKey: boolean
  hasKey: boolean
}

export interface WebSearchConfigResponse {
  success: boolean
  config: WebSearchConfig
  providers: WebSearchProviderMeta[]
  builtinWhitelist: string[]
}

export interface WebSearchTestResult {
  success: boolean
  provider?: string
  latency_ms?: number
  results?: Array<{ title: string; url: string; snippet: string }>
  error?: string
}

// ==================== API Functions ====================

export async function getWebSearchConfig(): Promise<WebSearchConfigResponse> {
  const response = await api.get('/web-search/config')
  return response.data
}

export async function saveWebSearchConfig(
  patch: Partial<WebSearchConfig>
): Promise<WebSearchConfigResponse> {
  const response = await api.put('/web-search/config', patch)
  return response.data
}

export async function testWebSearch(params: {
  provider?: string
  api_key?: string
  query?: string
}): Promise<WebSearchTestResult> {
  const response = await api.post('/web-search/test', params, { timeout: 40000 })
  return response.data
}
