/**
 * Assistants Store - 助手管理状态
 *
 * 与后端数据库同步，管理助手列表和当前选中助手。
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Assistant, AssistantCreateRequest, AssistantUpdateRequest } from '@/types/assistant'
import * as assistantsApi from '@/api/assistants'

export const useAssistantsStore = defineStore('assistants', () => {
  // ==================== State ====================
  const assistants = ref<Assistant[]>([])
  const activeAssistantId = ref<string | null>(null)
  const isLoading = ref(false)
  const isInitialized = ref(false)

  // ==================== Getters ====================
  const activeAssistant = computed(() =>
    activeAssistantId.value
      ? assistants.value.find(a => a.id === activeAssistantId.value) ?? null
      : null
  )

  const defaultAssistant = computed(() =>
    assistants.value.find(a => a.isDefault) ?? assistants.value[0] ?? null
  )

  const builtInAssistants = computed(() =>
    assistants.value.filter(a => a.isBuiltIn)
  )

  const customAssistants = computed(() =>
    assistants.value.filter(a => !a.isBuiltIn)
  )

  const allTags = computed(() => {
    const tags = new Set<string>()
    for (const a of assistants.value) {
      for (const t of a.tags) tags.add(t)
    }
    return Array.from(tags)
  })

  // ==================== Actions ====================

  async function initialize() {
    if (isInitialized.value) return
    isLoading.value = true
    try {
      const result = await assistantsApi.getAssistants()
      assistants.value = result.assistants
      isInitialized.value = true
    } catch (err) {
      console.error('Failed to load assistants:', err)
    } finally {
      isLoading.value = false
    }
  }

  async function refresh() {
    isLoading.value = true
    try {
      const result = await assistantsApi.getAssistants()
      assistants.value = result.assistants
    } catch (err) {
      console.error('Failed to refresh assistants:', err)
    } finally {
      isLoading.value = false
    }
  }

  async function createAssistant(data: AssistantCreateRequest): Promise<Assistant | null> {
    try {
      const result = await assistantsApi.createAssistant(data)
      if (result.success) {
        assistants.value.push(result.assistant)
        return result.assistant
      }
    } catch (err) {
      console.error('Failed to create assistant:', err)
    }
    return null
  }

  async function updateAssistant(id: string, data: AssistantUpdateRequest): Promise<Assistant | null> {
    try {
      const result = await assistantsApi.updateAssistant(id, data)
      if (result.success) {
        const idx = assistants.value.findIndex(a => a.id === id)
        if (idx !== -1) assistants.value[idx] = result.assistant
        return result.assistant
      }
    } catch (err) {
      console.error('Failed to update assistant:', err)
    }
    return null
  }

  async function deleteAssistant(id: string): Promise<boolean> {
    try {
      const result = await assistantsApi.deleteAssistant(id)
      if (result.success) {
        assistants.value = assistants.value.filter(a => a.id !== id)
        if (activeAssistantId.value === id) activeAssistantId.value = null
        return true
      }
    } catch (err) {
      console.error('Failed to delete assistant:', err)
    }
    return false
  }

  async function setDefault(id: string): Promise<boolean> {
    try {
      const result = await assistantsApi.setDefaultAssistant(id)
      if (result.success) {
        for (const a of assistants.value) {
          a.isDefault = a.id === id
        }
        return true
      }
    } catch (err) {
      console.error('Failed to set default assistant:', err)
    }
    return false
  }

  function setActiveAssistant(id: string | null) {
    activeAssistantId.value = id
  }

  function getAssistantById(id: string): Assistant | undefined {
    return assistants.value.find(a => a.id === id)
  }

  return {
    // State
    assistants,
    activeAssistantId,
    isLoading,
    isInitialized,
    // Getters
    activeAssistant,
    defaultAssistant,
    builtInAssistants,
    customAssistants,
    allTags,
    // Actions
    initialize,
    refresh,
    createAssistant,
    updateAssistant,
    deleteAssistant,
    setDefault,
    setActiveAssistant,
    getAssistantById,
  }
})
