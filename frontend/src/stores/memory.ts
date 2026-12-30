/**
 * Memory Store - 跨会话记忆状态
 *
 * 与后端数据库同步，管理用户记忆事实。
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { MemoryFact, MemoryFactCreateRequest } from '@/types/assistant'
import * as memoryApi from '@/api/memory'

export const useMemoryStore = defineStore('memory', () => {
  // ==================== State ====================
  const facts = ref<MemoryFact[]>([])
  const isLoading = ref(false)
  let revision = 0
  let scope: string | undefined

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
    const request = ++revision
    scope = assistantId
    facts.value = []
    isLoading.value = true
    try {
      const result = await memoryApi.getMemoryFacts(assistantId)
      if (request === revision) facts.value = result.facts
      return true
    } catch (err) {
      console.error('Failed to load memory facts:', err)
      return false
    } finally {
      if (request === revision) isLoading.value = false
    }
  }

  async function addFact(data: MemoryFactCreateRequest): Promise<MemoryFact | null> {
    try {
      const result = await memoryApi.addMemoryFact(data)
      if (result.success) {
        if ((result.fact.assistantId || undefined) === scope) facts.value.unshift(result.fact)
        return result.fact
      }
    } catch (err) {
      console.error('Failed to add memory fact:', err)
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
        if (assistantId === scope) facts.value = []
        return true
      }
    } catch (err) {
      console.error('Failed to clear memory facts:', err)
    }
    return false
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
    deleteFact,
    clearFacts,
  }
})
