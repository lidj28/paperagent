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

interface ProviderResponse {
  success: boolean
  provider: Provider
}

interface SuccessResponse {
  success: boolean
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
 * Get a single provider by ID
 */
export async function getProvider(providerId: string): Promise<ProviderResponse> {
  const response = await api.get(`/llm-providers/${providerId}`)
  return response.data
}

/**
 * Create a new provider
 */
export async function createProvider(provider: Provider): Promise<ProviderResponse> {
  const response = await api.post('/llm-providers', provider)
  return response.data
}

/**
 * Update an existing provider
 */
export async function updateProvider(providerId: string, provider: Provider): Promise<ProviderResponse> {
  const response = await api.put(`/llm-providers/${providerId}`, provider)
  return response.data
}

/**
 * Delete a provider
 */
export async function deleteProvider(providerId: string): Promise<SuccessResponse> {
  const response = await api.delete(`/llm-providers/${providerId}`)
  return response.data
}

/**
 * Upsert (create or update) a provider
 */
export async function upsertProvider(provider: Provider): Promise<ProviderResponse> {
  const response = await api.post('/llm-providers/upsert', provider)
  return response.data
}

/**
 * Bulk sync providers from frontend to backend
 * Replaces all existing providers with the provided list
 */
export async function syncProviders(
  providers: Provider[],
  activeModel?: ActiveModel | null
): Promise<ProvidersListResponse> {
  const response = await api.post('/llm-providers/sync', {
    providers,
    activeModel,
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

/**
 * Set the active model
 */
export async function setActiveModel(providerId: string, modelId: string): Promise<ActiveModelResponse> {
  const response = await api.put('/llm-providers/active-model', {
    providerId,
    modelId,
  })
  return response.data
}

/**
 * Clear the active model
 */
export async function clearActiveModel(): Promise<SuccessResponse> {
  const response = await api.delete('/llm-providers/active-model')
  return response.data
}

// ==================== Export ====================

export default {
  getProviders,
  getProvider,
  createProvider,
  updateProvider,
  deleteProvider,
  upsertProvider,
  syncProviders,
  getActiveModel,
  setActiveModel,
  clearActiveModel,
}
