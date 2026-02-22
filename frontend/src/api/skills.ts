/**
 * Skills API — 后端 CRUD + Registry
 *
 * 所有 Skill 数据持久化到后端 SQLite，
 * 前端不再使用 localStorage。
 */
import api from './client'
import type { Skill } from '@/types/skill'

// ==================== Types ====================

export interface SkillCreateRequest {
  name: string
  description?: string
  emoji?: string
  avatar?: string
  color?: string
  systemPrompt?: string
  promptVariables?: Array<{
    name: string
    label: string
    type?: string
    default?: string
    description?: string
    required?: boolean
    options?: string[]
  }>
  hideContext?: boolean
  defaultModelId?: string
  defaultProviderId?: string
  temperature?: number
  maxTokens?: number
  topP?: number
  frequencyPenalty?: number
  presencePenalty?: number
  toolIds?: string[]
  knowledgeBaseIds?: string[]
  mcpServerIds?: string[]
  mcpMode?: string
  webSearchEnabled?: boolean
  maxContextMessages?: number
  contextStrategy?: string
  includeDateTime?: boolean
  includeSummary?: boolean
  contextInstructions?: string
  outputFormat?: string
  outputLanguage?: string
  streamEnabled?: boolean
  showThinking?: boolean
  category?: string
  tags?: string[]
}

export interface SkillUpdateRequest {
  name?: string
  description?: string
  emoji?: string
  avatar?: string
  color?: string
  system_prompt?: string
  prompt_variables?: Array<Record<string, unknown>>
  hide_context?: boolean
  default_model_id?: string
  default_provider_id?: string
  temperature?: number
  max_tokens?: number
  top_p?: number
  frequency_penalty?: number
  presence_penalty?: number
  tool_ids?: string[]
  knowledge_base_ids?: string[]
  mcp_server_ids?: string[]
  mcp_mode?: string
  web_search_enabled?: boolean
  max_context_messages?: number
  context_strategy?: string
  include_date_time?: boolean
  include_summary?: boolean
  context_instructions?: string
  output_format?: string
  output_language?: string
  stream_enabled?: boolean
  show_thinking?: boolean
  enabled?: boolean
  category?: string
  tags?: string[]
  sort_order?: number
}

/** .claude/skills/ 目录中的 registry skill */
export interface RegistrySkill {
  name: string
  description: string
  allowedTools: string[]
  license: string
  author: string
  version?: string
  references: string[]
  scripts: string[]
  enabled: boolean
}

/** Agent-skill 映射（静态配置） */
export interface AgentSkillMapping {
  agentId: string
  agentName: string
  role: string
  skills: string[]
}

export const AGENT_SKILL_MAPPINGS: AgentSkillMapping[] = [
  { agentId: 'reader_main', agentName: 'Reader', role: 'Literature Agent', skills: ['literature-review'] },
  { agentId: 'analyst_main', agentName: 'Analyst', role: 'Technical Analyst', skills: ['statistical-analysis', 'transformers'] },
  { agentId: 'critic_main', agentName: 'Critic', role: 'Quality Reviewer', skills: ['peer-review'] },
  { agentId: 'evaluator_main', agentName: 'Evaluator', role: 'Final Scorer', skills: ['scholar-evaluation'] },
  { agentId: 'reporter_main', agentName: 'Reporter', role: 'Document Generator', skills: ['scientific-writing'] },
]

// ==================== CRUD API ====================

/**
 * 获取所有 Skill（从后端数据库）
 */
export async function getSkills(): Promise<{ success: boolean; skills: Skill[] }> {
  const response = await api.get('/skills')
  return response.data
}

/**
 * 获取单个 Skill
 */
export async function getSkill(id: string): Promise<{ success: boolean; skill: Skill }> {
  const response = await api.get(`/skills/${id}`)
  return response.data
}

/**
 * 创建 Skill
 */
export async function createSkill(data: SkillCreateRequest): Promise<{ success: boolean; skill: Skill }> {
  const response = await api.post('/skills', data)
  return response.data
}

/**
 * 更新 Skill
 */
export async function updateSkill(id: string, data: SkillUpdateRequest): Promise<{ success: boolean; skill: Skill }> {
  const response = await api.put(`/skills/${id}`, data)
  return response.data
}

/**
 * 删除 Skill
 */
export async function deleteSkill(id: string): Promise<{ success: boolean }> {
  const response = await api.delete(`/skills/${id}`)
  return response.data
}

/**
 * 复制 Skill
 */
export async function duplicateSkill(id: string): Promise<{ success: boolean; skill: Skill }> {
  const response = await api.post(`/skills/${id}/duplicate`)
  return response.data
}

/**
 * 记录 Skill 使用
 */
export async function recordSkillUsage(id: string): Promise<{ success: boolean }> {
  const response = await api.post(`/skills/${id}/record-usage`)
  return response.data
}

// ==================== Registry API (.claude/skills/) ====================

/**
 * 获取 .claude/skills/ 目录的技能列表（只读）
 */
export async function listRegistrySkills(): Promise<{ success: boolean; skills: RegistrySkill[] }> {
  const response = await api.get('/skills/registry')
  return response.data
}

/**
 * 重新加载 .claude/skills/ 技能
 */
export async function reloadRegistry(): Promise<{ success: boolean; count: number }> {
  const response = await api.post('/skills/registry/reload')
  return response.data
}

// ==================== Import / Export API ====================

/**
 * 导出 Skill 为可分享的 JSON
 */
export async function exportSkillToJson(id: string): Promise<{ success: boolean; data: Record<string, unknown> }> {
  const response = await api.get(`/skills/${id}/export`)
  return response.data
}

/**
 * 从 JSON 数据导入 Skill
 */
export async function importSkillFromJson(data: Record<string, unknown>): Promise<{ success: boolean; skill: Skill }> {
  const response = await api.post('/skills/import', data)
  return response.data
}
