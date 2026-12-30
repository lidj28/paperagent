/**
 * LLM Providers API - sync frontend provider store to backend database
 */
import api from './client'
import type { Provider, ActiveModel } from '@/types/provider'

// ==================== Response Types ====================

interface ProvidersListResponse {
  success: boolean
  providers: Provider[]
  activeModel: ActiveModel | null
}

interface ActiveModelResponse {
  success: boolean
  activeModel: ActiveModel | null
}

// ==================== API Functions ====================

/**
 * List all LLM providers from backend
 */
export async function getProviders(): Promise<ProvidersListResponse> {
  const response = await api.get('/llm-providers')
  return response.data
}

/**
 * Bulk sync providers from frontend to backend
 * Submit changed rows and explicit deletions. Omitting activeModel preserves the selection.
 */
export async function syncProviders(
  providers: Provider[],
  activeModel?: ActiveModel | null,
  removedIds: string[] = [],
): Promise<ProvidersListResponse> {
  const response = await api.post('/llm-providers/sync', {
    providers,
    activeModel,
    removedIds,
  })
  return response.data
}

/**
 * Get the currently active model
 */
export async function getActiveModel(): Promise<ActiveModelResponse> {
  const response = await api.get('/llm-providers/active-model')
  return response.data
}
