/**
 * Skills Store — 后端同步版
 *
 * Skill 数据持久化到后端 SQLite，前端通过 API 进行 CRUD。
 * 保留客户端逻辑：变量替换、验证、搜索、执行上下文。
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Skill, SkillContext, SkillTopic } from '@/types/skill'
import {
  SKILL_CATEGORIES,
  createDefaultContext,
  processPromptTemplate,
  validateVariables,
} from '@/types/skill'
import * as skillsApi from '@/api/skills'

const ACTIVE_SKILL_KEY = 'paperagent_active_skill'

type SkillEvent =
  | 'skill:added'
  | 'skill:updated'
  | 'skill:deleted'
  | 'skill:activated'
  | 'topic:added'
  | 'topic:updated'
  | 'topic:deleted'

type SkillEventHandler = (data: unknown) => void

export const useSkillsStore = defineStore('skills', () => {
  // ==================== State ====================
  const skills = ref<Map<string, Skill>>(new Map())
  const categories = ref(SKILL_CATEGORIES)
  const activeSkillId = ref<string | null>(null)
  const topics = ref<Map<string, SkillTopic>>(new Map())
  const executionContext = ref<SkillContext>(createDefaultContext())
  const isLoading = ref(false)
  const isInitialized = ref(false)

  // Event system
  const listeners = new Map<SkillEvent, Set<SkillEventHandler>>()

  function emit(event: SkillEvent, data?: unknown): void {
    listeners.get(event)?.forEach((fn) => fn(data))
  }

  function on(event: SkillEvent, handler: SkillEventHandler): () => void {
    if (!listeners.has(event)) listeners.set(event, new Set())
    listeners.get(event)!.add(handler)
    return () => listeners.get(event)?.delete(handler)
  }

  // ==================== Getters ====================

  const allSkills = computed(() => Array.from(skills.value.values()))
  const enabledSkills = computed(() => allSkills.value.filter((s) => s.enabled))
  const systemSkills = computed(() => allSkills.value.filter((s) => s.isSystem))
  const userSkills = computed(() => allSkills.value.filter((s) => !s.isSystem))

  const activeSkill = computed(() => {
    if (!activeSkillId.value) return null
    return skills.value.get(activeSkillId.value) || null
  })

  const skillsByCategory = computed(() => {
    const result: Record<string, Skill[]> = {}
    for (const cat of categories.value) {
      result[cat.id] = allSkills.value.filter((s) => s.category === cat.id)
    }
    return result
  })

  const skillsByTag = computed(() => {
    const result: Record<string, Skill[]> = {}
    for (const skill of allSkills.value) {
      for (const tag of skill.tags) {
        if (!result[tag]) result[tag] = []
        result[tag].push(skill)
      }
    }
    return result
  })

  const allTags = computed(() => {
    const tags = new Set<string>()
    for (const skill of allSkills.value) {
      skill.tags.forEach((t) => tags.add(t))
    }
    return Array.from(tags).sort()
  })

  const allTopics = computed(() => Array.from(topics.value.values()))

  const recentSkills = computed(() =>
    allSkills.value
      .filter((s) => s.lastUsedAt)
      .sort((a, b) => (b.lastUsedAt || '').localeCompare(a.lastUsedAt || ''))
      .slice(0, 10),
  )

  const frequentSkills = computed(() =>
    allSkills.value
      .filter((s) => s.usageCount > 0)
      .sort((a, b) => b.usageCount - a.usageCount)
      .slice(0, 10),
  )

  // ==================== Actions (async, backend-synced) ====================

  async function fetchSkills(): Promise<void> {
    isLoading.value = true
    try {
      const result = await skillsApi.getSkills()
      if (result.success && result.skills) {
        skills.value = new Map(result.skills.map((s) => [s.id, s]))
      }
    } catch (e) {
      console.error('Failed to fetch skills:', e)
    } finally {
      isLoading.value = false
    }
  }

  function getSkill(skillId: string): Skill | undefined {
    return skills.value.get(skillId)
  }

  async function addSkill(skillData: Partial<Skill>): Promise<Skill | null> {
    try {
      const result = await skillsApi.createSkill(skillData as skillsApi.SkillCreateRequest)
      if (result.success && result.skill) {
        skills.value.set(result.skill.id, result.skill)
        emit('skill:added', result.skill)
        return result.skill
      }
    } catch (e) {
      console.error('Failed to create skill:', e)
    }
    return null
  }

  async function updateSkill(skillId: string, updates: Partial<Skill>): Promise<Skill | null> {
    try {
      const result = await skillsApi.updateSkill(skillId, updates as skillsApi.SkillUpdateRequest)
      if (result.success && result.skill) {
        skills.value.set(skillId, result.skill)
        emit('skill:updated', result.skill)
        return result.skill
      }
    } catch (e) {
      console.error('Failed to update skill:', e)
    }
    return null
  }

  async function deleteSkill(skillId: string): Promise<boolean> {
    const skill = skills.value.get(skillId)
    if (skill?.isSystem) return false

    try {
      const result = await skillsApi.deleteSkill(skillId)
      if (result.success) {
        skills.value.delete(skillId)
        if (activeSkillId.value === skillId) {
          activeSkillId.value = null
          localStorage.removeItem(ACTIVE_SKILL_KEY)
        }
        emit('skill:deleted', { id: skillId })
        return true
      }
    } catch (e) {
      console.error('Failed to delete skill:', e)
    }
    return false
  }

  function setActiveSkill(skillId: string | null): void {
    activeSkillId.value = skillId
    if (skillId) {
      localStorage.setItem(ACTIVE_SKILL_KEY, skillId)
    } else {
      localStorage.removeItem(ACTIVE_SKILL_KEY)
    }
    emit('skill:activated', { id: skillId })
  }

  async function duplicateSkill(skillId: string): Promise<Skill | null> {
    try {
      const result = await skillsApi.duplicateSkill(skillId)
      if (result.success && result.skill) {
        skills.value.set(result.skill.id, result.skill)
        emit('skill:added', result.skill)
        return result.skill
      }
    } catch (e) {
      console.error('Failed to duplicate skill:', e)
    }
    return null
  }

  async function setSkillEnabled(skillId: string, enabled: boolean): Promise<void> {
    await updateSkill(skillId, { enabled } as Partial<Skill>)
  }

  async function reorderSkills(skillIds: string[]): Promise<void> {
    // 批量更新 sortOrder
    for (let i = 0; i < skillIds.length; i++) {
      const skill = skills.value.get(skillIds[i])
      if (skill) {
        skill.sortOrder = i
        // 非关键操作，fire-and-forget
        skillsApi.updateSkill(skillIds[i], { sort_order: i } as skillsApi.SkillUpdateRequest).catch(() => {})
      }
    }
  }

  // ==================== Prompt & Execution ====================

  async function recordUsage(skillId: string): Promise<void> {
    const skill = skills.value.get(skillId)
    if (skill) {
      // Optimistic update
      skill.usageCount++
      skill.lastUsedAt = new Date().toISOString()
      // Backend sync
      skillsApi.recordSkillUsage(skillId).catch(() => {})
    }
  }

  function buildSystemPrompt(skillId: string, variables?: Record<string, string>): string {
    const skill = skills.value.get(skillId)
    if (!skill) return ''

    return processPromptTemplate(skill.systemPrompt, variables || {}, {
      currentDate: skill.includeDateTime,
      currentTime: skill.includeDateTime,
    })
  }

  function validateContext(
    skillId: string,
    values: Record<string, string>,
  ): { valid: boolean; errors: Record<string, string> } {
    const skill = skills.value.get(skillId)
    if (!skill) return { valid: true, errors: {} }
    return validateVariables(skill.promptVariables, values)
  }

  function setExecutionContext(ctx: Partial<SkillContext>): void {
    executionContext.value = { ...executionContext.value, ...ctx }
  }

  function getDefaultVariables(skillId: string): Record<string, string> {
    const skill = skills.value.get(skillId)
    if (!skill) return {}
    const result: Record<string, string> = {}
    for (const v of skill.promptVariables) {
      if (v.default !== undefined) result[v.name] = v.default
    }
    return result
  }

  // ==================== Topic Management (client-side for now) ====================

  function addTopic(data: Omit<SkillTopic, 'id' | 'createdAt'>): SkillTopic {
    const topic: SkillTopic = {
      ...data,
      id: crypto.randomUUID(),
      createdAt: new Date().toISOString(),
    }
    topics.value.set(topic.id, topic)
    emit('topic:added', topic)
    return topic
  }

  function updateTopic(topicId: string, updates: Partial<SkillTopic>): void {
    const topic = topics.value.get(topicId)
    if (topic) {
      Object.assign(topic, updates)
      emit('topic:updated', topic)
    }
  }

  function deleteTopic(topicId: string): void {
    topics.value.delete(topicId)
    emit('topic:deleted', { id: topicId })
  }

  // ==================== Search ====================

  function searchSkills(query: string): Skill[] {
    const q = query.toLowerCase()
    return allSkills.value.filter(
      (s) =>
        s.name.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        s.tags.some((t) => t.toLowerCase().includes(q)) ||
        (s.category && s.category.toLowerCase().includes(q)),
    )
  }

  // ==================== Import/Export (backend API) ====================

  async function exportSkill(skillId: string): Promise<string | null> {
    try {
      const result = await skillsApi.exportSkillToJson(skillId)
      if (result.success && result.data) {
        return JSON.stringify(result.data, null, 2)
      }
    } catch (e) {
      console.error('Failed to export skill:', e)
    }
    return null
  }

  async function importSkill(jsonData: string): Promise<Skill | null> {
    try {
      const data = JSON.parse(jsonData)
      const result = await skillsApi.importSkillFromJson(data)
      if (result.success && result.skill) {
        skills.value.set(result.skill.id, result.skill)
        emit('skill:added', result.skill)
        return result.skill
      }
    } catch (e) {
      console.error('Failed to import skill:', e)
    }
    return null
  }

  async function exportAllSkills(): Promise<string> {
    const exports: Record<string, unknown>[] = []
    for (const skill of userSkills.value) {
      try {
        const result = await skillsApi.exportSkillToJson(skill.id)
        if (result.success && result.data) {
          exports.push(result.data)
        }
      } catch {
        // skip failed exports
      }
    }
    return JSON.stringify(exports, null, 2)
  }

  async function importSkills(jsonData: string): Promise<number> {
    try {
      const data: Record<string, unknown>[] = JSON.parse(jsonData)
      let count = 0
      for (const skillData of data) {
        try {
          const result = await skillsApi.importSkillFromJson(skillData)
          if (result.success && result.skill) {
            skills.value.set(result.skill.id, result.skill)
            emit('skill:added', result.skill)
            count++
          }
        } catch {
          // skip failed imports
        }
      }
      return count
    } catch (e) {
      console.error('Failed to import skills:', e)
      return 0
    }
  }

  // ==================== Initialization ====================

  async function initialize(): Promise<void> {
    if (isInitialized.value) return

    // Restore active skill from localStorage
    const savedActiveId = localStorage.getItem(ACTIVE_SKILL_KEY)
    if (savedActiveId) activeSkillId.value = savedActiveId

    // Fetch from backend
    await fetchSkills()

    // Validate activeSkillId still exists
    if (activeSkillId.value && !skills.value.has(activeSkillId.value)) {
      activeSkillId.value = null
      localStorage.removeItem(ACTIVE_SKILL_KEY)
    }

    // Set default active skill if none
    if (!activeSkillId.value && enabledSkills.value.length > 0) {
      const defaultSkill = enabledSkills.value.find((s) => s.name === '默认助手')
      if (defaultSkill) {
        activeSkillId.value = defaultSkill.id
        localStorage.setItem(ACTIVE_SKILL_KEY, defaultSkill.id)
      }
    }

    isInitialized.value = true
  }

  // Auto-initialize
  initialize()

  return {
    // State
    skills,
    categories,
    activeSkillId,
    topics,
    executionContext,
    isLoading,
    isInitialized,

    // Getters
    allSkills,
    enabledSkills,
    systemSkills,
    userSkills,
    activeSkill,
    skillsByCategory,
    skillsByTag,
    allTags,
    allTopics,
    recentSkills,
    frequentSkills,

    // Actions
    fetchSkills,
    getSkill,
    addSkill,
    updateSkill,
    deleteSkill,
    setActiveSkill,
    duplicateSkill,
    setSkillEnabled,
    reorderSkills,

    // Prompt & Execution
    recordUsage,
    buildSystemPrompt,
    validateContext,
    setExecutionContext,
    getDefaultVariables,

    // Topics
    addTopic,
    updateTopic,
    deleteTopic,

    // Search
    searchSkills,

    // Import/Export
    exportSkill,
    importSkill,
    exportAllSkills,
    importSkills,

    // Events
    on,

    // Lifecycle
    initialize,
  }
})
