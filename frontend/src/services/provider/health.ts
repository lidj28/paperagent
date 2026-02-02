/**
 * Provider Health Check Service
 *
 * Tests provider connectivity and API key validity.
 */

import type { Provider, Model, TestConnectionResult } from '@/types/provider'

// ==================== Types ====================

export interface HealthCheckOptions {
  /** Timeout in milliseconds */
  timeout?: number
  /** Test model to use (if not specified, uses first available) */
  testModel?: string
  /** Whether to fetch available models */
  fetchModels?: boolean
}

export interface HealthStatus {
  providerId: string
  status: 'healthy' | 'degraded' | 'unhealthy' | 'unknown'
  latency?: number
  lastChecked: number
  error?: string
  models?: Model[]
}

// ==================== Health Check Functions ====================

/**
 * Test provider connection and API key validity
 */
export async function testProviderConnection(
  provider: Provider,
  options: HealthCheckOptions = {}
): Promise<TestConnectionResult> {
  const { timeout = 10000, fetchModels = false } = options

  const startTime = Date.now()

  try {
    // Build test request based on provider type
    const testResult = await performConnectionTest(provider, timeout, fetchModels)

    return {
      success: true,
      latency: Date.now() - startTime,
      models: testResult.models,
    }
  } catch (error: any) {
    return {
      success: false,
      error: parseConnectionError(error),
      latency: Date.now() - startTime,
    }
  }
}

/**
 * Perform the actual connection test
 */
async function performConnectionTest(
  provider: Provider,
  timeout: number,
  fetchModels: boolean
): Promise<{ models?: Model[] }> {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeout)

  try {
    // For most providers, test by fetching models list
    if (fetchModels || shouldFetchModels(provider)) {
      const models = await fetchProviderModels(provider, controller.signal)
      return { models }
    }

    // Otherwise, do a simple API ping
    await pingProvider(provider, controller.signal)
    return {}
  } finally {
    clearTimeout(timeoutId)
  }
}

/**
 * Determine if we should fetch models for this provider
 */
function shouldFetchModels(provider: Provider): boolean {
  // Providers that support /v1/models endpoint
  const supportsModelsEndpoint = [
    'openai',
    'openrouter',
    'ollama',
    'newapi',
    'siliconflow',
    'deepseek',
    'groq',
    'together',
    'fireworks',
  ]

  return supportsModelsEndpoint.includes(provider.type)
}

/**
 * Fetch available models from provider
 */
async function fetchProviderModels(
  provider: Provider,
  signal: AbortSignal
): Promise<Model[]> {
  const url = buildModelsUrl(provider)
  const headers = buildHeaders(provider)

  const response = await fetch(url, {
    method: 'GET',
    headers,
    signal,
  })

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: ${response.statusText}`)
  }

  const data = await response.json()

  // Parse models based on provider format
  return parseModelsResponse(data, provider)
}

/**
 * Simple ping to verify API connectivity
 */
async function pingProvider(
  provider: Provider,
  signal: AbortSignal
): Promise<void> {
  // For Anthropic, we can't easily ping without making a completion request
  // For Gemini, similar situation
  // So we just verify the host is reachable

  const url = new URL(provider.apiHost)
  const pingUrl = `${url.origin}/`

  const response = await fetch(pingUrl, {
    method: 'HEAD',
    signal,
  })

  // Any response (even 404) means the server is reachable
  if (!response.ok && response.status >= 500) {
    throw new Error(`Server error: ${response.status}`)
  }
}

/**
 * Build models endpoint URL
 */
function buildModelsUrl(provider: Provider): string {
  let host = provider.apiHost
  if (host.endsWith('/')) {
    host = host.slice(0, -1)
  }

  // Handle different API formats
  if (host.endsWith('/v1')) {
    return `${host}/models`
  }

  // Ollama uses different endpoint
  if (provider.type === 'ollama') {
    return `${host}/api/tags`
  }

  return `${host}/v1/models`
}

/**
 * Build request headers
 */
function buildHeaders(provider: Provider): Record<string, string> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  }

  if (provider.apiKey) {
    headers['Authorization'] = `Bearer ${provider.apiKey}`
  }

  // OpenRouter requires extra headers
  if (provider.type === 'openrouter') {
    headers['HTTP-Referer'] = globalThis.location?.origin || 'https://paperagent.app'
    headers['X-Title'] = 'PaperAgent'
  }

  // Add custom headers
  if (provider.customHeaders) {
    Object.assign(headers, provider.customHeaders)
  }

  return headers
}

/**
 * Parse models response based on provider format
 */
function parseModelsResponse(data: any, provider: Provider): Model[] {
  // Ollama format
  if (provider.type === 'ollama' && data.models) {
    return data.models.map((m: any) => ({
      id: m.name,
      name: m.name,
      providerId: provider.id,
      contextLength: 4096, // Ollama doesn't provide this
      capabilities: {
        text: true,
        stream: true,
        vision: m.name.includes('vision') || m.name.includes('llava'),
        functionCall: false,
        embedding: m.name.includes('embed'),
        reasoning: false,
      },
    }))
  }

  // OpenAI-compatible format
  if (data.data && Array.isArray(data.data)) {
    return data.data.map((m: any) => ({
      id: m.id,
      name: m.id,
      providerId: provider.id,
      contextLength: m.context_length || 4096,
      capabilities: {
        text: true,
        stream: true,
        vision: /vision|4o|gemini.*pro/i.test(m.id),
        functionCall: /gpt-4|gpt-3.5|claude|gemini/i.test(m.id),
        embedding: /embed|bge-|e5-/i.test(m.id),
        reasoning: /^o1|^o3/i.test(m.id),
      },
    }))
  }

  return []
}

/**
 * Parse connection error into user-friendly message
 */
function parseConnectionError(error: any): string {
  if (error.name === 'AbortError') {
    return '连接超时，请检查网络或 API 地址'
  }

  if (error.message?.includes('fetch')) {
    return '无法连接到服务器，请检查网络或 API 地址'
  }

  if (error.message?.includes('401')) {
    return 'API 密钥无效或已过期'
  }

  if (error.message?.includes('403')) {
    return '访问被拒绝，请检查 API 权限'
  }

  if (error.message?.includes('429')) {
    return '请求过于频繁，请稍后重试'
  }

  if (error.message?.includes('5')) {
    return '服务器错误，请稍后重试'
  }

  return error.message || '连接失败'
}

// ==================== Health Status Cache ====================

const healthStatusCache = new Map<string, HealthStatus>()

/**
 * Get cached health status for a provider
 */
export function getHealthStatus(providerId: string): HealthStatus | undefined {
  return healthStatusCache.get(providerId)
}

/**
 * Update health status cache
 */
export function updateHealthStatus(
  providerId: string,
  result: TestConnectionResult
): HealthStatus {
  const status: HealthStatus = {
    providerId,
    status: result.success ? 'healthy' : 'unhealthy',
    latency: result.latency,
    lastChecked: Date.now(),
    error: result.error,
    models: result.models,
  }

  healthStatusCache.set(providerId, status)
  return status
}

/**
 * Clear health status cache
 */
export function clearHealthStatusCache(): void {
  healthStatusCache.clear()
}

/**
 * Check if health status is stale (older than 5 minutes)
 */
export function isHealthStatusStale(providerId: string): boolean {
  const status = healthStatusCache.get(providerId)
  if (!status) return true

  const staleThreshold = 5 * 60 * 1000 // 5 minutes
  return Date.now() - status.lastChecked > staleThreshold
}

// ==================== Batch Health Check ====================

/**
 * Check health of multiple providers in parallel
 */
export async function checkProvidersHealth(
  providers: Provider[],
  options: HealthCheckOptions = {}
): Promise<Map<string, HealthStatus>> {
  const results = new Map<string, HealthStatus>()

  const checks = providers.map(async (provider) => {
    const result = await testProviderConnection(provider, options)
    const status = updateHealthStatus(provider.id, result)
    results.set(provider.id, status)
  })

  await Promise.allSettled(checks)
  return results
}
