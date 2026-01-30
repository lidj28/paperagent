/**
 * Enhanced Skills Store
 * Skill/Assistant management with prompt templates, topics, and execution context
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Skill, SkillCategory, SkillContext, SkillTopic } from '@/types/skill'
import {
  SYSTEM_SKILLS,
  SKILL_CATEGORIES,
  createSkill,
  createDefaultContext,
  processPromptTemplate,
  validateVariables,
} from '@/types/skill'

const STORAGE_KEY = 'paperagent_skills'
const ACTIVE_SKILL_KEY = 'paperagent_active_skill'
const TOPICS_KEY = 'paperagent_skill_topics'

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
      .slice(0, 10)
  )

  const frequentSkills = computed(() =>
    allSkills.value
      .filter((s) => s.usageCount > 0)
      .sort((a, b) => b.usageCount - a.usageCount)
      .slice(0, 10)
  )

  // ==================== Actions ====================

  function getSkill(skillId: string): Skill | undefined {
    return skills.value.get(skillId)
  }

  function addSkill(skillData: Partial<Skill>): Skill {
    const skill = createSkill(skillData)
    skills.value.set(skill.id, skill)
    persist()
    emit('skill:added', skill)
    return skill
  }

  function updateSkill(skillId: string, updates: Partial<Skill>): void {
    const skill = skills.value.get(skillId)
    if (skill) {
      Object.assign(skill, updates, { updatedAt: new Date().toISOString() })
      persist()
      emit('skill:updated', skill)
    }
  }

  function deleteSkill(skillId: string): void {
    const skill = skills.value.get(skillId)
    if (skill && !skill.isSystem) {
      skills.value.delete(skillId)
      if (activeSkillId.value === skillId) {
        activeSkillId.value = null
      }
      // Remove from topics
      for (const topic of topics.value.values()) {
        topic.skillIds = topic.skillIds.filter((id) => id !== skillId)
      }
      persist()
      persistTopics()
      emit('skill:deleted', { id: skillId })
    }
  }

  function setActiveSkill(skillId: string | null): void {
    activeSkillId.value = skillId
    localStorage.setItem(ACTIVE_SKILL_KEY, skillId || '')
    emit('skill:activated', { id: skillId })
  }

  function duplicateSkill(skillId: string): Skill | null {
    const original = skills.value.get(skillId)
    if (!original) return null

    const copy = createSkill({
      ...original,
      name: `${original.name} (副本)`,
      isSystem: false,
      usageCount: 0,
      lastUsedAt: undefined,
    })
    skills.value.set(copy.id, copy)
    persist()
    emit('skill:added', copy)
    return copy
  }

  function setSkillEnabled(skillId: string, enabled: boolean): void {
    const skill = skills.value.get(skillId)
    if (skill) {
      skill.enabled = enabled
      skill.updatedAt = new Date().toISOString()
      persist()
    }
  }

  function reorderSkills(skillIds: string[]): void {
    skillIds.forEach((id, index) => {
      const skill = skills.value.get(id)
      if (skill) skill.sortOrder = index
    })
    persist()
  }

  // ==================== Prompt & Execution ====================

  function recordUsage(skillId: string): void {
    const skill = skills.value.get(skillId)
    if (skill) {
      skill.usageCount++
      skill.lastUsedAt = new Date().toISOString()
      persist()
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
    values: Record<string, string>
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

  // ==================== Topic Management ====================

  function addTopic(data: Omit<SkillTopic, 'id' | 'createdAt'>): SkillTopic {
    const topic: SkillTopic = {
      ...data,
      id: crypto.randomUUID(),
      createdAt: new Date().toISOString(),
    }
    topics.value.set(topic.id, topic)
    persistTopics()
    emit('topic:added', topic)
    return topic
  }

  function updateTopic(topicId: string, updates: Partial<SkillTopic>): void {
    const topic = topics.value.get(topicId)
    if (topic) {
      Object.assign(topic, updates)
      persistTopics()
      emit('topic:updated', topic)
    }
  }

  function deleteTopic(topicId: string): void {
    topics.value.delete(topicId)
    persistTopics()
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
        (s.category && s.category.toLowerCase().includes(q))
    )
  }

  // ==================== Import/Export ====================

  function exportSkill(skillId: string): string | null {
    const skill = skills.value.get(skillId)
    if (!skill) return null
    return JSON.stringify(skill, null, 2)
  }

  function importSkill(jsonData: string): Skill | null {
    try {
      const data = JSON.parse(jsonData)
      const skill = createSkill({ ...data, id: undefined, isSystem: false })
      skills.value.set(skill.id, skill)
      persist()
      emit('skill:added', skill)
      return skill
    } catch (e) {
      console.error('Failed to import skill:', e)
      return null
    }
  }

  function exportAllSkills(): string {
    return JSON.stringify(userSkills.value, null, 2)
  }

  function importSkills(jsonData: string): number {
    try {
      const data: Skill[] = JSON.parse(jsonData)
      let count = 0
      for (const skillData of data) {
        const skill = createSkill({ ...skillData, id: undefined, isSystem: false })
        skills.value.set(skill.id, skill)
        count++
      }
      persist()
      return count
    } catch (e) {
      console.error('Failed to import skills:', e)
      return 0
    }
  }

  // ==================== Persistence ====================

  function persist(): void {
    try {
      const data = Array.from(skills.value.values())
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist skills:', e)
    }
  }

  function persistTopics(): void {
    try {
      const data = Array.from(topics.value.values())
      localStorage.setItem(TOPICS_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist topics:', e)
    }
  }

  function load(): void {
    try {
      const data = localStorage.getItem(STORAGE_KEY)
      if (data) {
        const parsed: Skill[] = JSON.parse(data)
        skills.value = new Map(parsed.map((s) => [s.id, s]))
      }

      const activeId = localStorage.getItem(ACTIVE_SKILL_KEY)
      if (activeId) activeSkillId.value = activeId

      const topicData = localStorage.getItem(TOPICS_KEY)
      if (topicData) {
        const parsed: SkillTopic[] = JSON.parse(topicData)
        topics.value = new Map(parsed.map((t) => [t.id, t]))
      }
    } catch (e) {
      console.error('Failed to load skills:', e)
    }
  }

  function initialize(): void {
    load()

    // Register system skills if not present
    for (const skillDef of SYSTEM_SKILLS) {
      const existingSystem = allSkills.value.find((s) => s.isSystem && s.name === skillDef.name)
      if (!existingSystem) {
        const skill = createSkill(skillDef)
        skills.value.set(skill.id, skill)
      }
    }

    // Set default active skill if none
    if (!activeSkillId.value && enabledSkills.value.length > 0) {
      const defaultSkill = enabledSkills.value.find((s) => s.name === '默认助手')
      if (defaultSkill) activeSkillId.value = defaultSkill.id
    }

    persist()
  }

  // Initialize
  initialize()

  return {
    // State
    skills,
    categories,
    activeSkillId,
    topics,
    executionContext,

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
    persist,
    load,
  }
})
