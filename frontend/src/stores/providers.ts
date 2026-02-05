/**
 * LLM Providers Store - Pinia state management
 *
 * Syncs with backend database for cross-browser/client sharing.
 * Falls back to localStorage when backend is unavailable.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { LLMProvider, LLMModel, ActiveModel, ProviderType, TestConnectionResult, ProviderApiOptions } from '@/types/llm'
import { BUILT_IN_PROVIDERS, getBuiltInProviderConfig } from '@/config/providers'
import { testProviderConnection, fetchProviderModels } from '@/services/llm'
import * as llmProvidersApi from '@/api/llmProviders'

const STORAGE_KEY = 'paperagent_llm_providers'
const ACTIVE_MODEL_KEY = 'paperagent_active_model'

export const useProvidersStore = defineStore('providers', () => {
  // ==================== State ====================
  const providers = ref<LLMProvider[]>([])
  const activeModel = ref<ActiveModel | null>(null)
  const isLoading = ref(false)
  const error = ref<string | null>(null)
  const isSynced = ref(false) // Whether we've synced with backend

  // ==================== Getters ====================
  const enabledProviders = computed(() => providers.value.filter((p) => p.enabled))

  const currentProvider = computed(() =>
    activeModel.value ? providers.value.find((p) => p.id === activeModel.value?.providerId) : null
  )

  const currentModel = computed(() => {
    if (!activeModel.value || !currentProvider.value) return null
    return currentProvider.value.models.find((m) => m.id === activeModel.value?.modelId)
  })

  const allModels = computed(() => {
    const result: Array<{ provider: LLMProvider; model: LLMModel }> = []
    for (const provider of enabledProviders.value) {
      for (const model of provider.models) {
        result.push({ provider, model })
      }
    }
    return result
  })

  function getProviderById(id: string): LLMProvider | undefined {
    return providers.value.find((p) => p.id === id)
  }

  // ==================== Actions ====================

  /**
   * Initialize providers - tries backend first, falls back to localStorage
   */
  async function initialize() {
    isLoading.value = true
    error.value = null

    try {
      // Try to load from backend first
      const backendData = await loadFromBackend()

      if (backendData) {
        // Backend has data - use it
        providers.value = backendData.providers
        activeModel.value = backendData.activeModel
        isSynced.value = true
        // Also update localStorage as cache
        persistToLocalStorage()
      } else {
        // Backend empty or unavailable - try localStorage
        loadFromLocalStorage()

        // If we have localStorage data and backend is available, sync to backend
        if (providers.value.length > 0) {
          await syncToBackend()
        }
      }

      // Initialize built-in providers if empty (first run)
      if (providers.value.length === 0) {
        providers.value = BUILT_IN_PROVIDERS.map((config) => ({
          id: crypto.randomUUID(),
          type: config.type,
          name: config.name,
          apiHost: config.defaultApiHost,
          anthropicApiHost: config.defaultAnthropicApiHost,
          apiKey: '',
          models: [], // Always start with empty models - user adds them
          enabled: false,
          isBuiltIn: true,
          capabilities: config.capabilities,
          logo: config.logo,
          apiOptions: config.apiOptions,
          authType: 'apiKey' as const,
          createdAt: new Date().toISOString(),
          updatedAt: new Date().toISOString(),
        }))
        // Only save to localStorage for new installations
        // Don't sync empty providers to backend - wait until user configures them
        persistToLocalStorage()
      }

      // Set default active model if none and there are enabled providers
      if (!activeModel.value && enabledProviders.value.length > 0) {
        const firstProvider = enabledProviders.value[0]
        if (firstProvider.models.length > 0) {
          await setActiveModel(firstProvider.id, firstProvider.models[0].id)
        }
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to load providers'
      // Fallback to localStorage on error
      loadFromLocalStorage()
    } finally {
      isLoading.value = false
    }
  }

  /**
   * Load from backend API
   * Only returns data if backend has meaningful configuration (apiKey, enabled, or models)
   */
  async function loadFromBackend(): Promise<{ providers: LLMProvider[]; activeModel: ActiveModel | null } | null> {
    try {
      const response = await llmProvidersApi.getProviders()
      if (response.success && response.providers.length > 0) {
        // Check if any provider has actual user configuration
        // (not just empty built-in providers)
        const hasConfiguration = response.providers.some(
          (p) => p.apiKey || p.enabled || (p.models && p.models.length > 0)
        )

        if (hasConfiguration) {
          return {
            providers: response.providers,
            activeModel: response.activeModel,
          }
        }
      }
      return null
    } catch (e) {
      console.warn('Failed to load providers from backend:', e)
      return null
    }
  }

  /**
   * Load from localStorage (fallback)
   */
  function loadFromLocalStorage() {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored) {
      providers.value = JSON.parse(stored)
    }

    const storedActive = localStorage.getItem(ACTIVE_MODEL_KEY)
    if (storedActive) {
      activeModel.value = JSON.parse(storedActive)
    }
  }

  /**
   * Sync current state to backend
   */
  async function syncToBackend() {
    try {
      const response = await llmProvidersApi.syncProviders(providers.value, activeModel.value)
      if (response.success) {
        isSynced.value = true
      }
    } catch (e) {
      console.warn('Failed to sync providers to backend:', e)
    }
  }

  /**
   * Persist to localStorage (cache)
   */
  function persistToLocalStorage() {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(providers.value))
    if (activeModel.value) {
      localStorage.setItem(ACTIVE_MODEL_KEY, JSON.stringify(activeModel.value))
    }
  }

  /**
   * Persist changes - sync to backend and localStorage
   */
  async function persist() {
    // Always update localStorage as cache
    persistToLocalStorage()

    // Try to sync to backend
    try {
      await syncToBackend()
    } catch (e) {
      console.warn('Failed to persist to backend:', e)
    }
  }

  /**
   * Add or update a provider
   */
  async function upsertProvider(provider: Partial<LLMProvider> & { type: ProviderType }) {
    const now = new Date().toISOString()

    if (provider.id) {
      // Update existing
      const index = providers.value.findIndex((p) => p.id === provider.id)
      if (index !== -1) {
        providers.value[index] = {
          ...providers.value[index],
          ...provider,
          updatedAt: now,
        }
      }
    } else {
      // Create new
      const builtInConfig = getBuiltInProviderConfig(provider.type)
      const newProvider: LLMProvider = {
        id: crypto.randomUUID(),
        type: provider.type,
        name: provider.name || builtInConfig?.name || 'Custom Provider',
        apiHost: provider.apiHost || builtInConfig?.defaultApiHost || '',
        anthropicApiHost: provider.anthropicApiHost || builtInConfig?.defaultAnthropicApiHost,
        apiKey: provider.apiKey || '',
        apiVersion: provider.apiVersion,
        models: provider.models || builtInConfig?.defaultModels || [],
        enabled: provider.enabled ?? false,
        isBuiltIn: false,
        capabilities: provider.capabilities || builtInConfig?.capabilities,
        customHeaders: provider.customHeaders,
        timeout: provider.timeout,
        sortOrder: provider.sortOrder,
        logo: provider.logo || builtInConfig?.logo,
        serviceTier: provider.serviceTier,
        authType: provider.authType || 'apiKey',
        apiOptions: provider.apiOptions || builtInConfig?.apiOptions,
        rateLimit: provider.rateLimit,
        notes: provider.notes,
        createdAt: now,
        updatedAt: now,
      }
      providers.value.push(newProvider)
    }

    await persist()
  }

  /**
   * Remove a provider (only custom providers)
   */
  async function removeProvider(id: string) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider?.isBuiltIn) {
      throw new Error('Cannot delete built-in provider')
    }

    providers.value = providers.value.filter((p) => p.id !== id)

    // Clear active model if it was using this provider
    if (activeModel.value?.providerId === id) {
      activeModel.value = null
      localStorage.removeItem(ACTIVE_MODEL_KEY)
      try {
        await llmProvidersApi.clearActiveModel()
      } catch (e) {
        console.warn('Failed to clear active model in backend:', e)
      }
    }

    await persist()
  }

  /**
   * Toggle provider enabled state
   */
  async function toggleProvider(id: string, enabled?: boolean) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider) {
      provider.enabled = enabled ?? !provider.enabled
      provider.updatedAt = new Date().toISOString()
      await persist()
    }
  }

  /**
   * Update provider API key
   */
  async function updateApiKey(id: string, apiKey: string) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider) {
      provider.apiKey = apiKey
      provider.updatedAt = new Date().toISOString()
      await persist()
    }
  }

  /**
   * Update provider API host
   */
  async function updateApiHost(id: string, apiHost: string) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider) {
      provider.apiHost = apiHost
      provider.updatedAt = new Date().toISOString()
      await persist()
    }
  }

  /**
   * Update provider Anthropic API host (dual endpoint)
   */
  async function updateAnthropicApiHost(id: string, anthropicApiHost: string) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider) {
      provider.anthropicApiHost = anthropicApiHost
      provider.updatedAt = new Date().toISOString()
      await persist()
    }
  }

  /**
   * Update provider API options
   */
  async function updateApiOptions(id: string, apiOptions: ProviderApiOptions) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider) {
      provider.apiOptions = { ...provider.apiOptions, ...apiOptions }
      provider.updatedAt = new Date().toISOString()
      await persist()
    }
  }

  /**
   * Update provider custom headers
   */
  async function updateCustomHeaders(id: string, headers: Record<string, string>) {
    const provider = providers.value.find((p) => p.id === id)
    if (provider) {
      provider.customHeaders = headers
      provider.updatedAt = new Date().toISOString()
      await persist()
    }
  }

  /**
   * Update provider sort order
   */
  async function reorderProviders(providerIds: string[]) {
    providerIds.forEach((id, index) => {
      const provider = providers.value.find((p) => p.id === id)
      if (provider) {
        provider.sortOrder = index
      }
    })
    await persist()
  }

  /**
   * Set the active model for chat
   */
  async function setActiveModel(providerId: string, modelId: string) {
    activeModel.value = { providerId, modelId }
    localStorage.setItem(ACTIVE_MODEL_KEY, JSON.stringify(activeModel.value))

    // Sync to backend
    try {
      await llmProvidersApi.setActiveModel(providerId, modelId)
    } catch (e) {
      console.warn('Failed to set active model in backend:', e)
    }
  }

  /**
   * Test provider connection
   */
  async function testConnection(providerId: string): Promise<TestConnectionResult> {
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider) {
      return { success: false, error: 'Provider not found' }
    }

    try {
      const result = await testProviderConnection(provider.type, provider.apiHost, provider.apiKey)

      // Update models if returned
      if (result.success && result.models && result.models.length > 0) {
        provider.models = result.models
        provider.updatedAt = new Date().toISOString()
        await persist()
      }

      return result
    } catch (e) {
      return {
        success: false,
        error: e instanceof Error ? e.message : 'Connection failed',
      }
    }
  }

  /**
   * Fetch available models from provider
   */
  async function refreshModels(providerId: string): Promise<LLMModel[]> {
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider) return []

    try {
      const models = await fetchProviderModels(provider.type, provider.apiHost, provider.apiKey)
      if (models.length > 0) {
        provider.models = models
        provider.updatedAt = new Date().toISOString()
        await persist()
      }
      return models
    } catch (e) {
      console.error('Failed to fetch models:', e)
      return []
    }
  }

  /**
   * Add a custom model to a provider
   * @throws Error if model with same id or name already exists
   */
  async function addCustomModel(providerId: string, model: LLMModel) {
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider) {
      throw new Error('Provider not found')
    }

    // Check for duplicate model id
    if (provider.models.some((m) => m.id === model.id)) {
      throw new Error(`Model with id "${model.id}" already exists`)
    }

    // Check for duplicate model name
    if (provider.models.some((m) => m.name === model.name)) {
      throw new Error(`Model with name "${model.name}" already exists`)
    }

    model.isCustom = true
    provider.models.push(model)
    provider.updatedAt = new Date().toISOString()
    await persist()
  }

  /**
   * Clear all models from built-in providers (reset to empty)
   */
  async function clearBuiltInProviderModels() {
    for (const provider of providers.value) {
      if (provider.isBuiltIn) {
        provider.models = []
        provider.updatedAt = new Date().toISOString()
      }
    }
    await persist()
  }

  /**
   * Remove a model from a provider
   */
  async function removeModel(providerId: string, modelId: string) {
    const provider = providers.value.find((p) => p.id === providerId)
    if (provider) {
      provider.models = provider.models.filter((m) => m.id !== modelId)
      provider.updatedAt = new Date().toISOString()
      await persist()

      // Clear active model if it was this one
      if (activeModel.value?.providerId === providerId && activeModel.value?.modelId === modelId) {
        activeModel.value = null
        localStorage.removeItem(ACTIVE_MODEL_KEY)
        try {
          await llmProvidersApi.clearActiveModel()
        } catch (e) {
          console.warn('Failed to clear active model in backend:', e)
        }
      }
    }
  }

  return {
    // State
    providers,
    activeModel,
    isLoading,
    error,
    isSynced,

    // Getters
    enabledProviders,
    currentProvider,
    currentModel,
    allModels,
    getProviderById,

    // Actions
    initialize,
    upsertProvider,
    removeProvider,
    toggleProvider,
    updateApiKey,
    updateApiHost,
    updateAnthropicApiHost,
    updateApiOptions,
    updateCustomHeaders,
    reorderProviders,
    setActiveModel,
    testConnection,
    refreshModels,
    addCustomModel,
    removeModel,
    clearBuiltInProviderModels,
  }
})
