/**
 * Enhanced Skill (Assistant) Type Definitions
 * Aligned with Cherry-Studio's assistant architecture
 */

// ==================== Skill Types ====================

/**
 * Prompt template with variable support
 */
export interface PromptTemplate {
  /** Template content with {{variable}} placeholders */
  content: string
  /** Variable definitions */
  variables: PromptVariable[]
}

/**
 * Variable definition for prompt templates
 */
export interface PromptVariable {
  /** Variable name (used in {{name}} placeholders) */
  name: string
  /** Display label */
  label: string
  /** Variable type */
  type: 'text' | 'number' | 'select' | 'multiline' | 'file' | 'date'
  /** Default value */
  default?: string
  /** Description/hint */
  description?: string
  /** Required flag */
  required?: boolean
  /** Options for select type */
  options?: string[]
  /** Minimum value for number */
  min?: number
  /** Maximum value for number */
  max?: number
}

/**
 * Skill execution context
 */
export interface SkillContext {
  /** User-provided variable values */
  variables: Record<string, string>
  /** Whether to enable web search */
  webSearchEnabled: boolean
  /** Whether to use knowledge bases */
  knowledgeEnabled: boolean
  /** Additional context to prepend */
  additionalContext?: string
  /** Current date/time context */
  includeDateTime: boolean
  /** User info context */
  includeUserInfo: boolean
}

/**
 * Skill topic/grouping for organization
 */
export interface SkillTopic {
  id: string
  name: string
  description?: string
  icon?: string
  color?: string
  skillIds: string[]
  createdAt: string
}

/**
 * A skill/assistant profile that configures LLM behavior
 */
export interface Skill {
  id: string
  /** Display name */
  name: string
  /** Description of what this skill does */
  description: string
  /** Avatar/icon identifier */
  avatar?: string
  /** Emoji icon (alternative to avatar) */
  emoji?: string
  /** Custom color */
  color?: string

  // ==================== Prompt Configuration ====================
  /** System prompt (can contain {{variables}}) */
  systemPrompt: string
  /** User prompt template (optional) */
  userPromptTemplate?: PromptTemplate
  /** Prompt variables */
  promptVariables: PromptVariable[]
  /** Hide skill context from user (only show final response) */
  hideContext?: boolean

  // ==================== Model Configuration ====================
  /** Default model ID */
  defaultModelId?: string
  /** Default provider ID */
  defaultProviderId?: string
  /** Temperature override */
  temperature?: number
  /** Max tokens override */
  maxTokens?: number
  /** Top-p override */
  topP?: number
  /** Frequency penalty */
  frequencyPenalty?: number
  /** Presence penalty */
  presencePenalty?: number

  // ==================== Tool/Knowledge Integration ====================
  /** Associated tool IDs */
  toolIds: string[]
  /** Associated knowledge base IDs */
  knowledgeBaseIds: string[]
  /** MCP server IDs to use */
  mcpServerIds: string[]
  /** MCP mode: off/auto/manual */
  mcpMode: string
  /** Enable web search for this skill */
  webSearchEnabled: boolean
  /** Web search provider preference */
  webSearchProvider?: string

  // ==================== Context Configuration ====================
  /** Maximum context messages */
  maxContextMessages?: number
  /** Context compression strategy */
  contextStrategy?: 'none' | 'summarize' | 'sliding_window'
  /** Include datetime in context */
  includeDateTime: boolean
  /** Include conversation summary */
  includeSummary: boolean
  /** Custom context instructions */
  contextInstructions?: string

  // ==================== Output Configuration ====================
  /** Expected output format */
  outputFormat?: 'text' | 'markdown' | 'json' | 'code'
  /** Output language preference */
  outputLanguage?: string
  /** Enable streaming */
  streamEnabled: boolean
  /** Enable thinking/reasoning display */
  showThinking: boolean

  // ==================== Metadata ====================
  /** Is system built-in skill */
  isSystem: boolean
  /** Is skill enabled */
  enabled: boolean
  /** Skill category */
  category?: SkillCategory
  /** Tags for filtering */
  tags: string[]
  /** Sort order */
  sortOrder?: number
  /** Usage count */
  usageCount: number
  /** Last used timestamp */
  lastUsedAt?: string
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt: string
}

export type SkillCategory =
  | 'general'      // 通用
  | 'writing'      // 写作
  | 'coding'       // 编程
  | 'analysis'     // 分析
  | 'research'     // 研究
  | 'translation'  // 翻译
  | 'creative'     // 创意
  | 'productivity' // 效率
  | 'custom'       // 自定义

export const SKILL_CATEGORIES: Array<{ id: SkillCategory; name: string; icon: string }> = [
  { id: 'general', name: '通用', icon: 'smart_toy' },
  { id: 'writing', name: '写作', icon: 'edit_note' },
  { id: 'coding', name: '编程', icon: 'code' },
  { id: 'analysis', name: '分析', icon: 'analytics' },
  { id: 'research', name: '研究', icon: 'science' },
  { id: 'translation', name: '翻译', icon: 'translate' },
  { id: 'creative', name: '创意', icon: 'palette' },
  { id: 'productivity', name: '效率', icon: 'speed' },
  { id: 'custom', name: '自定义', icon: 'tune' },
]

// Legacy alias
export const DEFAULT_SKILL_CATEGORIES = SKILL_CATEGORIES

// ==================== Prompt Processing ====================

/**
 * Process prompt template with variable substitution
 */
export function processPromptTemplate(
  template: string,
  variables: Record<string, string>,
  context?: {
    currentDate?: boolean
    currentTime?: boolean
    userInfo?: Record<string, string>
  }
): string {
  let result = template

  // Substitute user-provided variables
  for (const [key, value] of Object.entries(variables)) {
    const regex = new RegExp(`\\{\\{\\s*${key}\\s*\\}\\}`, 'g')
    result = result.replace(regex, value)
  }

  // Built-in variables
  if (context?.currentDate) {
    result = result.replace(/\{\{\s*date\s*\}\}/g, new Date().toLocaleDateString())
    result = result.replace(/\{\{\s*datetime\s*\}\}/g, new Date().toLocaleString())
  }
  if (context?.currentTime) {
    result = result.replace(/\{\{\s*time\s*\}\}/g, new Date().toLocaleTimeString())
  }
  if (context?.userInfo) {
    for (const [key, value] of Object.entries(context.userInfo)) {
      const regex = new RegExp(`\\{\\{\\s*user\\.${key}\\s*\\}\\}`, 'g')
      result = result.replace(regex, value)
    }
  }

  // Remove unmatched variables
  result = result.replace(/\{\{[^}]+\}\}/g, '')

  return result.trim()
}

/**
 * Extract variable names from template
 */
export function extractVariables(template: string): string[] {
  const regex = /\{\{\s*(\w+)\s*\}\}/g
  const variables: string[] = []
  let match

  while ((match = regex.exec(template)) !== null) {
    const varName = match[1]
    // Skip built-in variables
    if (!['date', 'time', 'datetime'].includes(varName) && !varName.startsWith('user.')) {
      if (!variables.includes(varName)) {
        variables.push(varName)
      }
    }
  }

  return variables
}

/**
 * Validate variable values
 */
export function validateVariables(
  variables: PromptVariable[],
  values: Record<string, string>
): { valid: boolean; errors: Record<string, string> } {
  const errors: Record<string, string> = {}

  for (const v of variables) {
    const value = values[v.name]

    if (v.required && (!value || value.trim() === '')) {
      errors[v.name] = `${v.label} is required`
      continue
    }

    if (value && v.type === 'number') {
      const num = parseFloat(value)
      if (isNaN(num)) {
        errors[v.name] = `${v.label} must be a number`
      } else if (v.min !== undefined && num < v.min) {
        errors[v.name] = `${v.label} must be at least ${v.min}`
      } else if (v.max !== undefined && num > v.max) {
        errors[v.name] = `${v.label} must be at most ${v.max}`
      }
    }

    if (value && v.type === 'select' && v.options) {
      if (!v.options.includes(value)) {
        errors[v.name] = `Invalid option for ${v.label}`
      }
    }
  }

  return {
    valid: Object.keys(errors).length === 0,
    errors,
  }
}

// ==================== Built-in Skills ====================

export const SYSTEM_SKILLS: Omit<Skill, 'id' | 'createdAt' | 'updatedAt'>[] = [
  {
    name: '默认助手',
    description: '通用 AI 助手，可以帮助回答各种问题',
    avatar: 'smart_toy',
    systemPrompt: 'You are a helpful AI assistant. Respond concisely and accurately in the user\'s language.',
    promptVariables: [],
    toolIds: [],
    knowledgeBaseIds: [],
    mcpServerIds: [],
    mcpMode: 'off',
    tags: ['default'],
    isSystem: true,
    enabled: true,
    category: 'general',
    sortOrder: 0,
    usageCount: 0,
    webSearchEnabled: false,
    streamEnabled: true,
    showThinking: false,
    includeDateTime: false,
    includeSummary: false,
  },
  {
    name: '论文分析师',
    description: '专业的学术论文分析和解读助手',
    avatar: 'science',
    systemPrompt: `You are a professional academic paper analyst. When analyzing papers:
1. Identify key contributions and novelty
2. Evaluate methodology and experimental design
3. Assess statistical validity and reproducibility
4. Summarize findings with evidence citations
5. Identify limitations and future directions
Always cite specific sections, figures, or tables as evidence.`,
    promptVariables: [
      {
        name: 'focus',
        label: '分析重点',
        type: 'select',
        options: ['方法论', '实验设计', '结果分析', '全面分析'],
        default: '全面分析',
      },
    ],
    toolIds: [],
    knowledgeBaseIds: [],
    mcpServerIds: [],
    mcpMode: 'off',
    tags: ['research', 'academic'],
    isSystem: true,
    enabled: true,
    category: 'research',
    sortOrder: 1,
    usageCount: 0,
    webSearchEnabled: true,
    streamEnabled: true,
    showThinking: true,
    includeDateTime: false,
    includeSummary: false,
  },
  {
    name: '代码助手',
    description: '编程和代码分析助手',
    avatar: 'code',
    systemPrompt: `You are an expert programmer. When writing or reviewing code:
- Write clean, well-documented code
- Explain your approach before coding
- Use best practices and common patterns
- Consider edge cases and error handling
- Provide tests when appropriate`,
    promptVariables: [
      {
        name: 'language',
        label: '编程语言',
        type: 'select',
        options: ['Python', 'JavaScript', 'TypeScript', 'Java', 'Go', 'Rust', 'C++', 'Other'],
        default: 'Python',
      },
    ],
    toolIds: [],
    knowledgeBaseIds: [],
    mcpServerIds: [],
    mcpMode: 'off',
    tags: ['coding', 'development'],
    isSystem: true,
    enabled: true,
    category: 'coding',
    sortOrder: 2,
    usageCount: 0,
    webSearchEnabled: false,
    streamEnabled: true,
    showThinking: false,
    includeDateTime: false,
    includeSummary: false,
  },
  {
    name: '翻译官',
    description: '中英文学术翻译，保持专业术语准确',
    avatar: 'translate',
    systemPrompt: `You are a professional academic translator specializing in Chinese-English translation.
- Maintain academic tone and terminology accuracy
- Preserve the original meaning and nuance
- Use field-specific terminology consistently
- For ambiguous terms, provide the original in parentheses
Translate to {{targetLanguage}}.`,
    promptVariables: [
      {
        name: 'targetLanguage',
        label: '目标语言',
        type: 'select',
        options: ['Chinese', 'English'],
        default: 'Chinese',
        required: true,
      },
      {
        name: 'field',
        label: '专业领域',
        type: 'select',
        options: ['通用', '计算机科学', '医学', '法律', '商业', '文学'],
        default: '通用',
      },
    ],
    toolIds: [],
    knowledgeBaseIds: [],
    mcpServerIds: [],
    mcpMode: 'off',
    tags: ['translation', 'academic'],
    isSystem: true,
    enabled: true,
    category: 'translation',
    sortOrder: 3,
    usageCount: 0,
    webSearchEnabled: false,
    streamEnabled: true,
    showThinking: false,
    includeDateTime: false,
    includeSummary: false,
  },
  {
    name: '创意写作',
    description: '创意写作和内容创作助手',
    avatar: 'palette',
    systemPrompt: `You are a creative writing assistant. Help with:
- Story ideation and development
- Character creation
- Plot structure
- Writing style and voice
- Editing and refinement
Match the tone and style specified by the user.`,
    promptVariables: [
      {
        name: 'genre',
        label: '体裁',
        type: 'select',
        options: ['小说', '散文', '诗歌', '剧本', '博客', '广告文案'],
        default: '小说',
      },
      {
        name: 'tone',
        label: '语气',
        type: 'select',
        options: ['正式', '轻松', '幽默', '严肃', '诗意'],
        default: '轻松',
      },
    ],
    toolIds: [],
    knowledgeBaseIds: [],
    mcpServerIds: [],
    mcpMode: 'off',
    tags: ['writing', 'creative'],
    isSystem: true,
    enabled: true,
    category: 'creative',
    sortOrder: 4,
    usageCount: 0,
    webSearchEnabled: false,
    streamEnabled: true,
    showThinking: false,
    includeDateTime: false,
    includeSummary: false,
  },
]

// Legacy alias
export const BUILTIN_SKILLS = SYSTEM_SKILLS

// ==================== Skill Factory ====================

/**
 * Create a new skill with defaults
 */
export function createSkill(data: Partial<Skill>): Skill {
  const now = new Date().toISOString()
  return {
    id: crypto.randomUUID(),
    name: data.name || 'New Skill',
    description: data.description || '',
    avatar: data.avatar,
    emoji: data.emoji,
    color: data.color,
    systemPrompt: data.systemPrompt || '',
    userPromptTemplate: data.userPromptTemplate,
    promptVariables: data.promptVariables || [],
    hideContext: data.hideContext,
    defaultModelId: data.defaultModelId,
    defaultProviderId: data.defaultProviderId,
    temperature: data.temperature,
    maxTokens: data.maxTokens,
    topP: data.topP,
    frequencyPenalty: data.frequencyPenalty,
    presencePenalty: data.presencePenalty,
    toolIds: data.toolIds || [],
    knowledgeBaseIds: data.knowledgeBaseIds || [],
    mcpServerIds: data.mcpServerIds || [],
    mcpMode: data.mcpMode || 'off',
    webSearchEnabled: data.webSearchEnabled ?? false,
    webSearchProvider: data.webSearchProvider,
    maxContextMessages: data.maxContextMessages,
    contextStrategy: data.contextStrategy,
    includeDateTime: data.includeDateTime ?? false,
    includeSummary: data.includeSummary ?? false,
    contextInstructions: data.contextInstructions,
    outputFormat: data.outputFormat,
    outputLanguage: data.outputLanguage,
    streamEnabled: data.streamEnabled ?? true,
    showThinking: data.showThinking ?? false,
    isSystem: data.isSystem ?? false,
    enabled: data.enabled ?? true,
    category: data.category || 'custom',
    tags: data.tags || [],
    sortOrder: data.sortOrder,
    usageCount: data.usageCount ?? 0,
    lastUsedAt: data.lastUsedAt,
    createdAt: data.createdAt || now,
    updatedAt: data.updatedAt || now,
  }
}

/**
 * Create default execution context
 */
export function createDefaultContext(): SkillContext {
  return {
    variables: {},
    webSearchEnabled: false,
    knowledgeEnabled: false,
    includeDateTime: false,
    includeUserInfo: false,
  }
}
