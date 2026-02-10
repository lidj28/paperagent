/**
 * Memory Store - 跨会话记忆状态
 *
 * 与后端数据库同步，管理用户记忆事实。
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { MemoryFact, MemoryFactCreateRequest, MemoryFactUpdateRequest } from '@/types/assistant'
import * as memoryApi from '@/api/memory'

export const useMemoryStore = defineStore('memory', () => {
  // ==================== State ====================
  const facts = ref<MemoryFact[]>([])
  const isLoading = ref(false)

  // ==================== Getters ====================
  const factCount = computed(() => facts.value.length)

  const factsByCategory = computed(() => {
    const grouped: Record<string, MemoryFact[]> = {}
    for (const f of facts.value) {
      const cat = f.category || 'preference'
      if (!grouped[cat]) grouped[cat] = []
      grouped[cat].push(f)
    }
    return grouped
  })

  // ==================== Actions ====================

  async function loadFacts(assistantId?: string) {
    isLoading.value = true
    try {
      const result = await memoryApi.getMemoryFacts(assistantId)
      facts.value = result.facts
    } catch (err) {
      console.error('Failed to load memory facts:', err)
    } finally {
      isLoading.value = false
    }
  }

  async function addFact(data: MemoryFactCreateRequest): Promise<MemoryFact | null> {
    try {
      const result = await memoryApi.addMemoryFact(data)
      if (result.success) {
        facts.value.unshift(result.fact)
        return result.fact
      }
    } catch (err) {
      console.error('Failed to add memory fact:', err)
    }
    return null
  }

  async function updateFact(id: string, data: MemoryFactUpdateRequest): Promise<MemoryFact | null> {
    try {
      const result = await memoryApi.updateMemoryFact(id, data)
      if (result.success) {
        const idx = facts.value.findIndex(f => f.id === id)
        if (idx !== -1) facts.value[idx] = result.fact
        return result.fact
      }
    } catch (err) {
      console.error('Failed to update memory fact:', err)
    }
    return null
  }

  async function deleteFact(id: string): Promise<boolean> {
    try {
      const result = await memoryApi.deleteMemoryFact(id)
      if (result.success) {
        facts.value = facts.value.filter(f => f.id !== id)
        return true
      }
    } catch (err) {
      console.error('Failed to delete memory fact:', err)
    }
    return false
  }

  async function clearFacts(assistantId?: string): Promise<boolean> {
    try {
      const result = await memoryApi.clearMemoryFacts(assistantId)
      if (result.success) {
        if (assistantId) {
          facts.value = facts.value.filter(f => f.assistantId !== assistantId)
        } else {
          facts.value = []
        }
        return true
      }
    } catch (err) {
      console.error('Failed to clear memory facts:', err)
    }
    return false
  }

  async function triggerExtraction(
    messages: Array<{ role: string; content: string }>,
    assistantId?: string,
    topicId?: string,
  ) {
    try {
      const result = await memoryApi.extractFacts(messages, assistantId, topicId)
      if (result.success) {
        // Reload facts to get the updated list
        await loadFacts(assistantId)
        return result.stats
      }
    } catch (err) {
      console.error('Failed to extract facts:', err)
    }
    return null
  }

  return {
    // State
    facts,
    isLoading,
    // Getters
    factCount,
    factsByCategory,
    // Actions
    loadFacts,
    addFact,
    updateFact,
    deleteFact,
    clearFacts,
    triggerExtraction,
  }
})
