/**
 * LLM Providers Store - Pinia state management
 *
 * Syncs with backend database for cross-browser/client sharing.
 * Falls back to localStorage when backend is unavailable.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { LLMProvider, LLMModel, ActiveModel, ProviderType, TestConnectionResult } from '@/types/llm'
import { BUILT_IN_PROVIDERS, getBuiltInProviderConfig, getBuiltInSortOrder } from '@/config/providers'
import { testProviderConnection, fetchProviderModels } from '@/services/llm'
import { normalizeFetchedModel } from '@/utils/modelUtils'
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

  /**
   * 从内置配置生成一个未启用的 provider 实例
   */
  function createBuiltInProvider(config: (typeof BUILT_IN_PROVIDERS)[number], index: number): LLMProvider {
    const now = new Date().toISOString()
    return {
      id: crypto.randomUUID(),
      type: config.type,
      name: config.name,
      apiHost: config.defaultApiHost,
      anthropicApiHost: config.defaultAnthropicApiHost,
      apiKey: '',
      models: [],
      enabled: false,
      isBuiltIn: true,
      capabilities: config.capabilities,
      logo: config.logo,
      apiOptions: config.apiOptions,
      authType: 'apiKey' as const,
      sortOrder: index,
      createdAt: now,
      updatedAt: now,
    }
  }

  /**
   * 规范化历史数据里的模型（就地，不触发持久化）：
   * 旧代码 testConnection/refreshModels 直接落库后端原始 payload，
   * 缺 providerId/group，工具调用能力字段叫 tools 而非 functionCall。
   */
  function normalizeStoredModels() {
    for (const provider of providers.value) {
      for (let i = 0; i < provider.models.length; i++) {
        const m = provider.models[i] as LLMModel & { capabilities?: Record<string, boolean> }
        const caps = m.capabilities ?? {}
        provider.models[i] = {
          ...m,
          providerId: m.providerId || provider.id,
          name: m.name || m.id,
          contextLength: m.contextLength > 0 ? m.contextLength : 128000,
          capabilities: {
            text: caps.text ?? true,
            stream: caps.stream ?? true,
            vision: caps.vision ?? false,
            functionCall: caps.functionCall ?? caps.tools ?? false,
            embedding: caps.embedding ?? false,
            reasoning: caps.reasoning ?? false,
          },
        }
      }
    }
  }

  /**
   * 补种缺失的内置厂商（升级后新增的主流厂商要出现在老安装里），
   * 并给缺少 sortOrder 的内置厂商按声明顺序补排序。
   * 返回是否有变更。
   */
  function seedMissingBuiltIns(): boolean {
    const existingTypes = new Set(
      providers.value.filter((p) => p.isBuiltIn).map((p) => p.type)
    )
    let changed = false

    BUILT_IN_PROVIDERS.forEach((config, index) => {
      if (!existingTypes.has(config.type)) {
        providers.value.push(createBuiltInProvider(config, index))
        changed = true
      }
    })

    for (const p of providers.value) {
      // 后端序列化会把缺失的 sortOrder 变成 null，用 == null 同时覆盖两种情况
      if (p.isBuiltIn && p.sortOrder == null) {
        p.sortOrder = getBuiltInSortOrder(p.type)
        changed = true
      }
    }

    return changed
  }

  // ==================== Actions ====================

  /**
   * Initialize providers - tries backend first, falls back to localStorage
   */
  let confirmed: LLMProvider[] = []
  let writes = Promise.resolve()
  let epoch = 0
  const saving = ref(false)
  const copy = (rows: LLMProvider[]): LLMProvider[] => JSON.parse(JSON.stringify(rows))

  function cache() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(confirmed))
      if (activeModel.value) localStorage.setItem(ACTIVE_MODEL_KEY, JSON.stringify(activeModel.value))
      else localStorage.removeItem(ACTIVE_MODEL_KEY)
    } catch {
      // SQLite is authoritative. A full browser cache must not roll back a committed edit.
    }
  }

  async function initialize() {
    if (isLoading.value) return
    isLoading.value = true
    await writes
    error.value = null
    try {
      const response = await llmProvidersApi.getProviders()
      if (!response.success) throw new Error('无法读取模型配置')
      providers.value = response.providers
      activeModel.value = response.activeModel || null
      isSynced.value = true
      normalizeStoredModels()
      confirmed = copy(providers.value)
      if (providers.value.length) {
        if (seedMissingBuiltIns()) await persist()
        else cache()
      } else {
        // Import a legacy local installation only after a successful empty read.
        const local: LLMProvider[] = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
        const migrate = local.some(p => !p.isBuiltIn || p.enabled || p.apiKey || p.models?.length)
        providers.value = migrate ? local : []
        normalizeStoredModels()
        seedMissingBuiltIns()
        if (migrate) {
          const old = JSON.parse(localStorage.getItem(ACTIVE_MODEL_KEY) || 'null')
          const valid = old && providers.value.some(p => p.id === old.providerId && p.enabled &&
            p.models.some(m => m.id === old.modelId))
          await persist(valid ? old : undefined)
        } else {
          confirmed = copy(providers.value)
          cache()
        }
      }
    } catch (e) {
      error.value = error.value || (e instanceof Error ? e.message : '无法读取模型配置')
      isSynced.value = false
      // A transient failed read must never upload a stale local copy.
      if (!confirmed.length) {
        try {
          providers.value = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
          activeModel.value = JSON.parse(localStorage.getItem(ACTIVE_MODEL_KEY) || 'null')
          normalizeStoredModels()
          confirmed = copy(providers.value)
        } catch {
          providers.value = []
          activeModel.value = null
        }
      }
    } finally {
      isLoading.value = false
    }
  }

  function persist(selection?: ActiveModel) {
    const snapshot = copy(providers.value)
    const version = epoch
    const transaction = writes.then(async () => {
      if (version !== epoch) throw new Error('上一项未保存，请重新编辑')
      saving.value = true
      error.value = null
      try {
        if (!isSynced.value) throw new Error('未连接到模型配置服务，请先重新加载')
        const before = new Map(confirmed.map(p => [p.id, JSON.stringify(p)]))
        const changed = snapshot.filter(p => JSON.stringify(p) !== before.get(p.id))
        const present = new Set(snapshot.map(p => p.id))
        const removed = [...before.keys()].filter(id => !present.has(id))
        const result = await llmProvidersApi.syncProviders(changed, selection, removed)
        if (!result.success) throw new Error('模型配置保存失败')
        confirmed = snapshot
        activeModel.value = result.activeModel || null
        cache()
      } catch (e: any) {
        epoch++
        providers.value = copy(confirmed)
        const detail = e?.response?.data?.detail
        error.value = typeof detail === 'string' ? detail : '模型配置保存失败，已恢复原设置'
        throw new Error(error.value)
      } finally {
        saving.value = false
      }
    })
    writes = transaction.catch(() => {})
    return transaction
  }

  /**
   * Add or update a provider. Returns the created/updated provider.
   */
  async function upsertProvider(
    provider: Partial<LLMProvider> & { type: ProviderType }
  ): Promise<LLMProvider | undefined> {
    const now = new Date().toISOString()
    let result: LLMProvider | undefined

    if (provider.id) {
      // Update existing
      const index = providers.value.findIndex((p) => p.id === provider.id)
      if (index !== -1) {
        providers.value[index] = {
          ...providers.value[index],
          ...provider,
          updatedAt: now,
        }
        result = providers.value[index]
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
      result = newProvider
    }

    await persist()
    return result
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
   * Set the active model for chat
   */
  async function setActiveModel(providerId: string, modelId: string) {
    const provider = providers.value.find(p => p.id === providerId)
    if (!provider?.enabled || !provider.models.some(m => m.id === modelId)) {
      error.value = '请先启用提供商并添加模型'
      return false
    }
    try {
      await persist({ providerId, modelId })
      return true
    } catch {
      return false
    }
  }

  /**
   * Test provider connection
   */
  async function testConnection(providerId: string): Promise<TestConnectionResult> {
    await writes
    if (error.value) return { success: false, error: error.value }
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider) {
      return { success: false, error: 'Provider not found' }
    }

    try {
      const result = await testProviderConnection(provider.type, provider.apiHost, provider.apiKey)
      // 注意：不再用测试返回的模型覆盖 provider.models，
      // 模型的增删由「管理模型」弹窗显式操作，避免清掉用户编辑过的模型
      return result
    } catch (e) {
      return {
        success: false,
        error: e instanceof Error ? e.message : 'Connection failed',
      }
    }
  }

  /**
   * Fetch available models from provider API (no side effects).
   * Returns the normalized list for the manage-models popup to pick from.
   */
  async function fetchAvailableModels(providerId: string): Promise<LLMModel[]> {
    await writes
    if (error.value) throw new Error(error.value)
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider) return []

    const models = await fetchProviderModels(provider.type, provider.apiHost, provider.apiKey)
    return models.map((m) => normalizeFetchedModel(m as unknown as Record<string, unknown>, providerId))
  }

  /**
   * Bulk add models to a provider (skips ids that already exist)
   */
  async function addModels(providerId: string, models: LLMModel[]) {
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider || models.length === 0) return

    const existing = new Set(provider.models.map((m) => m.id))
    const fresh = models.filter((m) => !existing.has(m.id))
    if (fresh.length === 0) return

    provider.models.push(...fresh.map((m) => ({ ...m, providerId })))
    provider.updatedAt = new Date().toISOString()
    await persist()
  }

  /**
   * Update an existing model's editable fields (name/group/endpointType/contextLength/capabilities...)
   * Model id itself is immutable — remove and re-add to change id.
   */
  async function updateModel(providerId: string, modelId: string, patch: Partial<LLMModel>) {
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider) return

    const index = provider.models.findIndex((m) => m.id === modelId)
    if (index === -1) return

    // 与 addCustomModel 保持同一重名约束（列表隐藏 id 时重名无法区分）
    if (patch.name && provider.models.some((m) => m.id !== modelId && m.name === patch.name)) {
      throw new Error(`Model with name "${patch.name}" already exists`)
    }

    const current = provider.models[index]
    provider.models[index] = {
      ...current,
      ...patch,
      // id/providerId 不可通过 patch 修改
      id: current.id,
      providerId: current.providerId || providerId,
      capabilities: { ...current.capabilities, ...(patch.capabilities || {}) },
    }
    provider.updatedAt = new Date().toISOString()
    await persist()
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
   * Remove a model from a provider
   */
  async function removeModel(providerId: string, modelId: string) {
    await removeModels(providerId, [modelId])
  }

  /**
   * Bulk remove models from a provider (single persist round-trip)
   */
  async function removeModels(providerId: string, modelIds: string[]) {
    const provider = providers.value.find((p) => p.id === providerId)
    if (!provider || modelIds.length === 0) return

    const toRemove = new Set(modelIds)
    const before = provider.models.length
    provider.models = provider.models.filter((m) => !toRemove.has(m.id))
    if (provider.models.length === before) return

    provider.updatedAt = new Date().toISOString()
    await persist()

  }

  return {
    // State
    providers,
    activeModel,
    isLoading,
    error,
    isSynced,
    saving,

    // Getters
    enabledProviders,
    currentProvider,
    currentModel,

    // Actions
    initialize,
    upsertProvider,
    removeProvider,
    toggleProvider,
    updateApiKey,
    updateApiHost,
    setActiveModel,
    testConnection,
    fetchAvailableModels,
    addModels,
    updateModel,
    addCustomModel,
    removeModel,
    removeModels,
  }
})
