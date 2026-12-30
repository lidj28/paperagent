/**
 * Prompt Library Store - 提示词模板库状态
 *
 * 与后端数据库同步，管理全局提示词模板。
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { PromptTemplate, PromptTemplateCreateRequest, PromptTemplateUpdateRequest } from '@/types/assistant'
import * as templatesApi from '@/api/promptTemplates'

export const usePromptLibraryStore = defineStore('promptLibrary', () => {
  // ==================== State ====================
  const templates = ref<PromptTemplate[]>([])
  const isLoading = ref(false)
  const isInitialized = ref(false)

  // ==================== Actions ====================

  async function initialize() {
    if (isInitialized.value) return
    isLoading.value = true
    try {
      const result = await templatesApi.getPromptTemplates()
      templates.value = result.templates
      isInitialized.value = true
    } catch (err) {
      console.error('Failed to load prompt templates:', err)
    } finally {
      isLoading.value = false
    }
  }

  async function createTemplate(data: PromptTemplateCreateRequest): Promise<PromptTemplate | null> {
    try {
      const result = await templatesApi.createPromptTemplate(data)
      if (result.success) {
        templates.value.push(result.template)
        return result.template
      }
    } catch (err) {
      console.error('Failed to create template:', err)
    }
    return null
  }

  async function updateTemplate(id: string, data: PromptTemplateUpdateRequest): Promise<PromptTemplate | null> {
    try {
      const result = await templatesApi.updatePromptTemplate(id, data)
      if (result.success) {
        const idx = templates.value.findIndex(t => t.id === id)
        if (idx !== -1) templates.value[idx] = result.template
        return result.template
      }
    } catch (err) {
      console.error('Failed to update template:', err)
    }
    return null
  }

  async function deleteTemplate(id: string): Promise<boolean> {
    try {
      const result = await templatesApi.deletePromptTemplate(id)
      if (result.success) {
        templates.value = templates.value.filter(t => t.id !== id)
        return true
      }
    } catch (err) {
      console.error('Failed to delete template:', err)
    }
    return false
  }

  return {
    // State
    templates,
    isLoading,
    isInitialized,
    // Actions
    initialize,
    createTemplate,
    updateTemplate,
    deleteTemplate,
  }
})
