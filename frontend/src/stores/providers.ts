/**
 * Provider Store - 管理 LLM Provider 配置
 * TODO: 实现完整功能
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

interface Provider {
  id: string
  name: string
  type: string
  apiHost: string
  hasApiKey: boolean
  enabled: boolean
  defaultModel?: string
  models: Model[]
}

interface Model {
  id: string
  name: string
}

export const useProvidersStore = defineStore('providers', () => {
  const providers = ref<Provider[]>([])
  const defaultProviderId = ref<string | null>(null)
  const selectedProviderId = ref<string | null>(null)
  const selectedModelId = ref<string | null>(null)
  const isLoading = ref(false)
  const error = ref<string | null>(null)

  const defaultProvider = computed(() =>
    providers.value.find(p => p.id === defaultProviderId.value)
  )

  const selectedProvider = computed(() =>
    providers.value.find(p => p.id === selectedProviderId.value)
  )

  const selectedModel = computed(() => {
    const provider = selectedProvider.value
    if (!provider) return null
    return provider.models.find(m => m.id === selectedModelId.value)
  })

  const availableModels = computed(() => {
    const provider = selectedProvider.value
    return provider?.models || []
  })

  async function fetchProviders() {
    isLoading.value = true
    error.value = null
    try {
      const res = await fetch('/api/providers')
      const data = await res.json()
      providers.value = data.providers || []
      defaultProviderId.value = data.defaultProvider || null

      // 默认选择第一个 provider
      if (!selectedProviderId.value && providers.value.length > 0) {
        selectedProviderId.value = providers.value[0].id
        if (providers.value[0].models.length > 0) {
          selectedModelId.value = providers.value[0].models[0].id
        }
      }
    } catch (e) {
      error.value = String(e)
    } finally {
      isLoading.value = false
    }
  }

  function selectProvider(id: string) {
    selectedProviderId.value = id
    const provider = providers.value.find(p => p.id === id)
    if (provider && provider.models.length > 0) {
      selectedModelId.value = provider.defaultModel || provider.models[0].id
    }
  }

  function selectModel(modelId: string) {
    selectedModelId.value = modelId
  }

  return {
    providers,
    defaultProviderId,
    selectedProviderId,
    selectedModelId,
    defaultProvider,
    selectedProvider,
    selectedModel,
    availableModels,
    isLoading,
    error,
    fetchProviders,
    selectProvider,
    selectModel,
  }
})
