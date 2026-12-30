import api from './client'

// 数据源信息
export interface SourceInfo {
  name: string
  displayName: string
  isAvailable: boolean
}

// 数据源健康状态
export interface SourceHealth {
  source: string
  display_name: string
  is_available: boolean
  circuit_state: 'closed' | 'open' | 'half_open'
  consecutive_failures: number
  retry_after_seconds?: number
  request_count: number
  error_count: number
  error_rate: number
  last_success: number | null
  last_failure: number | null
}

// 订阅配置
export interface Subscription {
  id: string
  name: string
  description: string
  keywords: string[]
  exclude: string[]
  pdfOnly: boolean
  sources: string[]
  arxivCategories: string[]
  crawlFrequency: string
  maxResultsPerSource: number
  enabled: boolean
  lastCrawlAt?: string
  totalPapersFound: number
  paperCount?: number  // actual count from subscription_papers junction table
  createdAt: string
  updatedAt?: string
}

// 爬取结果
export interface CrawlResult {
  subscription_id?: string
  papers_fetched: number
  papers_stored: number
  papers_duplicated: number
  paper_ids: string[]
  papers_filtered: number
  sources_used: string[]
  errors: string[]
  duration_seconds: number
}

// 获取所有订阅
export async function getSubscriptions(): Promise<{ subscriptions: Subscription[] }> {
  const response = await api.get('/subscriptions')
  return response.data
}

// 创建订阅
export interface SubscriptionInput {
  name: string
  description?: string
  keywords?: string[]
  exclude?: string[]
  pdfOnly?: boolean
  sources?: string[]
  arxivCategories?: string[]
  crawlFrequency?: string
  maxResultsPerSource?: number
  enabled?: boolean
}

const mutationOptions = { timeout: 30000, _noRetry: true }

export async function createSubscription(data: SubscriptionInput): Promise<{ subscription: Subscription }> {
  const response = await api.post('/subscriptions', data, mutationOptions)
  return response.data
}

// 更新订阅
export async function updateSubscription(id: string, data: Partial<SubscriptionInput>): Promise<{ subscription: Subscription }> {
  const response = await api.put(`/subscriptions/${id}`, data, mutationOptions)
  return response.data
}

// 删除订阅
export async function deleteSubscription(id: string): Promise<{ success: boolean }> {
  const response = await api.delete(`/subscriptions/${id}`, mutationOptions)
  return response.data
}

// 立即爬取订阅
export async function crawlSubscription(id: string): Promise<{ success: boolean; result: CrawlResult }> {
  const response = await api.post(`/subscriptions/${id}/crawl`, {}, { ...mutationOptions, timeout: 600000 })
  return response.data
}

// 获取可用数据源列表
export async function getSources(): Promise<{ sources: SourceInfo[]; defaultSources: string[]; autoTriage?: boolean }> {
  const response = await api.get('/sources')
  return response.data
}

// 获取数据源健康状态
export async function getSourcesHealth(): Promise<{ sources: SourceHealth[] }> {
  const response = await api.get('/sources/health')
  return response.data
}
