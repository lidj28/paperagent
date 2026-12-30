/**
 * Assistants Store - 助手与话题状态
 *
 * 助手 CRUD 与后端同步；话题（Topic）按当前助手加载，
 * 排序与自动命名以后端为准（lastMessageAt / topic_updated 事件）。
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type {
  Assistant,
  AssistantCreateRequest,
  AssistantUpdateRequest,
  Topic,
} from '@/types/assistant'
import * as assistantsApi from '@/api/assistants'

export const useAssistantsStore = defineStore('assistants', () => {
  // ==================== State ====================
  const assistants = ref<Assistant[]>([])
  const isLoading = ref(false)
  const isInitialized = ref(false)

  /** 当前选中助手/话题（聊天主界面） */
  const currentAssistantId = ref<string | null>(null)
  const currentTopicId = ref<string | null>(null)
  /** 当前助手的话题列表（后端已按 pinned + lastMessageAt 排序） */
  const topics = ref<Topic[]>([])
  const topicsLoading = ref(false)

  // ==================== Getters ====================
  const currentAssistant = computed(() =>
    currentAssistantId.value
      ? assistants.value.find(a => a.id === currentAssistantId.value) ?? null
      : null
  )

  const currentTopic = computed(() =>
    currentTopicId.value
      ? topics.value.find(t => t.id === currentTopicId.value) ?? null
      : null
  )

  const defaultAssistant = computed(() =>
    assistants.value.find(a => a.isDefault) ?? assistants.value[0] ?? null
  )

  // ==================== 助手 Actions ====================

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
        if (currentAssistantId.value === id) {
          currentAssistantId.value = null
          currentTopicId.value = null
          topics.value = []
        }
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

  function getAssistantById(id: string): Assistant | undefined {
    return assistants.value.find(a => a.id === id)
  }

  // ==================== 话题 Actions ====================

  /** 切换当前助手并加载其话题；自动选中首个话题（无则置空） */
  async function selectAssistant(assistantId: string) {
    if (currentAssistantId.value === assistantId) return
    currentAssistantId.value = assistantId
    currentTopicId.value = null
    await loadTopics(assistantId)
    if (topics.value.length > 0) {
      currentTopicId.value = topics.value[0].id
    }
  }

  async function loadTopics(assistantId: string) {
    topicsLoading.value = true
    try {
      const result = await assistantsApi.getTopics(assistantId)
      // 防止慢响应覆盖：仅当仍是当前助手时生效
      if (currentAssistantId.value === assistantId) {
        topics.value = result.topics
      }
    } catch (err) {
      console.error('Failed to load topics:', err)
    } finally {
      topicsLoading.value = false
    }
  }

  async function createTopic(name?: string): Promise<Topic | null> {
    if (!currentAssistantId.value) return null
    try {
      const result = await assistantsApi.createTopic(currentAssistantId.value, name ? { name } : {})
      if (result.success) {
        topics.value.unshift(result.topic)
        currentTopicId.value = result.topic.id
        return result.topic
      }
    } catch (err) {
      console.error('Failed to create topic:', err)
    }
    return null
  }

  async function updateTopic(topicId: string, data: { name?: string; pinned?: boolean; promptOverride?: string }): Promise<boolean> {
    try {
      const result = await assistantsApi.updateTopic(topicId, data)
      if (result.success) {
        const idx = topics.value.findIndex(t => t.id === topicId)
        if (idx !== -1) topics.value[idx] = { ...topics.value[idx], ...result.topic }
        return true
      }
    } catch (err) {
      console.error('Failed to update topic:', err)
    }
    return false
  }

  async function deleteTopic(topicId: string): Promise<boolean> {
    try {
      const result = await assistantsApi.deleteTopic(topicId)
      if (result.success) {
        topics.value = topics.value.filter(t => t.id !== topicId)
        if (currentTopicId.value === topicId) {
          currentTopicId.value = topics.value[0]?.id ?? null
        }
        return true
      }
    } catch (err) {
      console.error('Failed to delete topic:', err)
    }
    return false
  }

  function selectTopic(topicId: string) {
    currentTopicId.value = topicId
  }

  /** 后端 topic_updated 事件（自动命名）→ 本地同步 */
  function applyTopicRename(topicId: string, name: string) {
    const t = topics.value.find(t => t.id === topicId)
    if (t) t.name = name
  }

  /** 消息发送后刷新话题元数据（messageCount/lastMessageAt 排序） */
  function touchTopic(topicId: string) {
    const idx = topics.value.findIndex(t => t.id === topicId)
    if (idx >= 0) {
      // 一轮对话 = user + assistant 两条
      topics.value[idx].messageCount = (topics.value[idx].messageCount || 0) + 2
      topics.value[idx].updatedAt = new Date().toISOString()
    }
    if (idx > 0) {
      // 未置顶话题冒泡到未置顶区顶部
      const t = topics.value[idx]
      if (!t.pinned) {
        topics.value.splice(idx, 1)
        const firstUnpinned = topics.value.findIndex(x => !x.pinned)
        topics.value.splice(firstUnpinned === -1 ? topics.value.length : firstUnpinned, 0, t)
      }
    }
  }

  return {
    // State
    assistants,
    isLoading,
    isInitialized,
    currentAssistantId,
    currentTopicId,
    topics,
    topicsLoading,
    // Getters
    currentAssistant,
    currentTopic,
    defaultAssistant,
    // 助手 Actions
    initialize,
    createAssistant,
    updateAssistant,
    deleteAssistant,
    setDefault,
    getAssistantById,
    // 话题 Actions
    selectAssistant,
    loadTopics,
    createTopic,
    updateTopic,
    deleteTopic,
    selectTopic,
    applyTopicRename,
    touchTopic,
  }
})
