/**
 * LLM Service - API calls for provider testing and model fetching
 */
import type { LLMModel, TestConnectionResult } from '@/types/llm'

/**
 * Test connection to a provider
 */
export async function testProviderConnection(
  type: string,
  apiHost: string,
  apiKey: string
): Promise<TestConnectionResult> {
  try {
    const response = await fetch('/api/llm/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type, apiHost, apiKey }),
    })

    if (!response.ok) {
      const error = await response.json()
      return { success: false, error: error.detail || 'Connection failed' }
    }

    const data = await response.json()
    if (data.success === false || data.error) return { success: false, error: data.error || '连接失败' }
    return {
      success: true,
      models: data.models || [],
    }
  } catch (e) {
    return {
      success: false,
      error: e instanceof Error ? e.message : 'Network error',
    }
  }
}

/**
 * Fetch available models from a provider
 */
export async function fetchProviderModels(
  type: string,
  apiHost: string,
  apiKey: string
): Promise<LLMModel[]> {
  try {
    const response = await fetch('/api/llm/models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type, apiHost, apiKey }),
    })

    const data = await response.json()
    if (!response.ok || data.error) throw new Error(data.detail || data.error || '读取模型失败')
    return data.models || []
  } catch (e) {
    throw e instanceof Error ? e : new Error('读取模型失败')
  }
}
