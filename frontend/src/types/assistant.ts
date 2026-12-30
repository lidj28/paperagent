/**
 * Assistant & Prompt Management Type Definitions
 *
 * 对齐 Cherry Studio 的 Assistant / Topic 概念，
 * 提供全局助手、话题、提示词模板和记忆管理类型。
 */

// ==================== Assistant ====================

export interface AssistantSettings {
  /** 包含的历史消息轮数 (默认 5) */
  contextCount: number
  /** 最大响应 token 数 */
  maxTokens: number
  /** 温度参数 */
  temperature: number
  /** 是否流式输出 */
  streamOutput: boolean
  /** 思考强度: off/low/medium/high */
  reasoningEffort?: string
  /** 是否默认启用联网搜索 */
  webSearchEnabled?: boolean
  /** 默认关联的知识库 ID 列表 */
  knowledgeBaseIds?: string[]
}

export const DEFAULT_ASSISTANT_SETTINGS: AssistantSettings = {
  contextCount: 5,
  maxTokens: 4096,
  temperature: 0.7,
  streamOutput: true,
  reasoningEffort: undefined,
  webSearchEnabled: false,
  knowledgeBaseIds: [],
}

export interface Assistant {
  id: string
  name: string
  emoji: string
  description: string
  systemPrompt: string
  modelProviderId?: string
  modelId?: string
  settings: AssistantSettings
  mcpMode: string
  mcpServers: string[]
  tags: string[]
  isBuiltIn: boolean
  isDefault: boolean
  sortOrder: number
  memoryEnabled: boolean
  createdAt: string
  updatedAt?: string
}

export interface AssistantCreateRequest {
  name: string
  emoji?: string
  description?: string
  systemPrompt?: string
  modelProviderId?: string
  modelId?: string
  settings?: Partial<AssistantSettings>
  mcpMode?: string
  mcpServers?: string[]
  tags?: string[]
  memoryEnabled?: boolean
}

export interface AssistantUpdateRequest {
  name?: string
  emoji?: string
  description?: string
  systemPrompt?: string
  modelProviderId?: string
  modelId?: string
  settings?: Partial<AssistantSettings>
  mcpMode?: string
  mcpServers?: string[]
  tags?: string[]
  sortOrder?: number
  memoryEnabled?: boolean
}

// ==================== Topic ====================

export interface Topic {
  id: string
  assistantId: string
  name: string
  promptOverride?: string
  pinned: boolean
  messageCount: number
  createdAt: string
  updatedAt?: string
  /** 最近一条消息时间（话题排序依据） */
  lastMessageAt?: string | null
}

export interface TopicCreateRequest {
  name?: string
  promptOverride?: string
}

export interface TopicUpdateRequest {
  name?: string
  promptOverride?: string
  pinned?: boolean
}

// ==================== Topic Message ====================

export interface TopicMessage {
  id: string
  topicId: string
  role: 'user' | 'assistant' | 'system'
  content: string
  blocks: Record<string, unknown>[]
  timestamp: string
  /** 重新生成产生的历史版本（content/blocks 始终镜像 activeVersion 指向的版本） */
  versions?: MessageVersion[]
  activeVersion?: number
}

export interface MessageVersion {
  content: string
  blocks: Record<string, unknown>[]
  timestamp: string
}

// ==================== Prompt Template ====================

export interface PromptTemplate {
  id: string
  title: string
  content: string
  category: string
  icon: string
  isBuiltIn: boolean
  sortOrder: number
  createdAt: string
  updatedAt?: string
}

export interface PromptTemplateCreateRequest {
  title: string
  content: string
  category?: string
  icon?: string
}

export interface PromptTemplateUpdateRequest {
  title?: string
  content?: string
  category?: string
  icon?: string
  sortOrder?: number
}

// ==================== Memory ====================

/**
 * Memory categories for user preference learning
 *
 * Response Preferences:
 * - response_style: How user prefers responses (concise vs detailed)
 * - output_format: Preferred formats (code blocks, tables, lists)
 * - language: Language preferences (Chinese, English, technical terms)
 * - communication: Interaction style (step-by-step, direct answers)
 *
 * User Background:
 * - expertise: User's expertise and technical background
 * - tools: Tools and environment (IDE, OS, frameworks)
 * - context: Current project or role context
 * - workflow: Work habits and methodologies
 *
 * Behavioral Instructions:
 * - do: Things user explicitly wants the assistant to do
 * - avoid: Things user explicitly wants the assistant NOT to do
 */
export type MemoryCategory =
  // Response Preferences
  | 'response_style'
  | 'output_format'
  | 'language'
  | 'communication'
  // User Background
  | 'expertise'
  | 'tools'
  | 'context'
  | 'workflow'
  // Behavioral Instructions
  | 'do'
  | 'avoid'
  // Legacy (for backward compatibility)
  | 'preference'
  | 'fact'
  | 'instruction'
  | 'style'

export interface MemoryFact {
  id: string
  assistantId?: string
  category: MemoryCategory
  content: string
  sourceTopicId?: string
  sourceMessageId?: string
  confidence: number
  createdAt: string
  updatedAt?: string
}

export interface MemoryFactCreateRequest {
  assistantId?: string
  category?: MemoryCategory
  content: string
  confidence?: number
}
