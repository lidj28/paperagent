/**
 * Reasoning/Thinking Parameter Builder
 * Based on Cherry-Studio's getReasoningEffort implementation
 *
 * Supports multiple providers and their different thinking parameter formats:
 * - Anthropic: thinking.budget_tokens
 * - OpenAI: reasoning_effort
 * - Gemini: extra_body.google.thinking_config
 * - Qwen/DeepSeek/Doubao/etc: enable_thinking, thinking, etc.
 */

import type { Provider, Model } from '@/types/provider'
import type { ReasoningEffort } from './executor'

// Effort ratio for calculating thinking budgets (from Cherry-Studio)
export const EFFORT_RATIO: Record<string, number> = {
  off: 0,
  low: 0.05,
  medium: 0.5,
  high: 0.8,
  very_high: 0.9,
}

// Token limits for different reasoning models
const TOKEN_LIMITS: Record<string, { min: number; max: number }> = {
  // Claude models
  'claude-3-7-sonnet': { min: 1024, max: 64000 },
  'claude-3.7-sonnet': { min: 1024, max: 64000 },
  'claude-sonnet-4': { min: 1024, max: 64000 },
  'claude-opus-4': { min: 1024, max: 32000 },
  'claude-haiku-4': { min: 1024, max: 64000 },

  // Gemini models
  'gemini-2.5-flash': { min: 512, max: 24576 },
  'gemini-flash': { min: 0, max: 24576 },
  'gemini-pro': { min: 128, max: 32768 },

  // Qwen models
  'qwen-plus': { min: 0, max: 81920 },
  'qwen-turbo': { min: 0, max: 38912 },
  'qwen-flash': { min: 0, max: 81920 },
  'qwen3': { min: 1024, max: 38912 },
}

/**
 * Check if a model supports reasoning based on model ID patterns
 */
export function isReasoningModel(modelId: string): boolean {
  const id = modelId.toLowerCase()

  // Reasoning model patterns
  const patterns = [
    // OpenAI
    /^o1/, /^o3/, /^gpt-5/,
    // Claude
    /claude-3[.-]7-sonnet/, /claude-sonnet-4/, /claude-opus-4/, /claude-haiku-4/,
    // Gemini
    /gemini.*thinking/, /gemini-2\.5/, /gemini-3/,
    // Qwen
    /qwen.*thinking/, /qwq/, /qvq/, /qwen3/, /qwen-plus/, /qwen-turbo/,
    // DeepSeek
    /deepseek-v3/, /deepseek-chat/, /deepseek.*reasoner/,
    // Doubao
    /doubao.*thinking/, /doubao-seed/,
    // Others
    /hunyuan.*t1/, /hunyuan-a13b/,
    /glm-z1/, /glm-4\.[567]/,
    /grok-[34]/, /mimo-v2/, /kimi-k2/,
    /reasoning/, /reasoner/, /think/,
  ]

  return patterns.some(pattern => pattern.test(id))
}

/**
 * Find token limit for a model
 */
function findTokenLimit(modelId: string): { min: number; max: number } | undefined {
  const id = modelId.toLowerCase()
  for (const [pattern, limits] of Object.entries(TOKEN_LIMITS)) {
    if (id.includes(pattern)) {
      return limits
    }
  }
  return undefined
}

/**
 * Calculate thinking budget based on effort and token limits
 */
function calculateBudget(
  effort: ReasoningEffort,
  modelId: string,
  maxTokens?: number
): number {
  if (effort === 'off') return 0

  const effortRatio = EFFORT_RATIO[effort] || 0.5
  const tokenLimit = findTokenLimit(modelId)

  if (!tokenLimit) {
    // Fallback budget
    return Math.floor(10000 * effortRatio) + 1024
  }

  const budget = Math.floor((tokenLimit.max - tokenLimit.min) * effortRatio + tokenLimit.min)

  if (maxTokens) {
    return Math.max(1024, Math.min(budget, Math.floor(maxTokens * effortRatio)))
  }

  return Math.max(1024, budget)
}

/**
 * Get reasoning parameters for Anthropic API
 */
export function getAnthropicReasoningParams(
  model: Model,
  effort?: ReasoningEffort,
  maxTokens?: number
): {
  thinking?: { type: 'enabled' | 'disabled'; budget_tokens?: number }
  temperature?: undefined
  needsBetaHeader?: boolean
} {
  if (!effort || effort === 'off' || !isReasoningModel(model.id)) {
    return {}
  }

  const budgetTokens = calculateBudget(effort, model.id, maxTokens)

  return {
    thinking: {
      type: 'enabled',
      budget_tokens: budgetTokens,
    },
    temperature: undefined, // Must be unset when thinking is enabled
    needsBetaHeader: true,
  }
}

/**
 * Get reasoning parameters for OpenAI-compatible API
 */
export function getOpenAIReasoningParams(
  model: Model,
  provider: Provider,
  effort?: ReasoningEffort,
  maxTokens?: number
): Record<string, unknown> {
  if (!effort || effort === 'off' || !isReasoningModel(model.id)) {
    return {}
  }

  const id = model.id.toLowerCase()
  const providerId = provider.id?.toLowerCase() || provider.type.toLowerCase()

  // OpenAI o1/o3 and GPT-5 series: reasoning_effort
  if (id.match(/^(o1|o3|gpt-5)/)) {
    const effortMap: Record<string, string> = {
      low: 'low',
      medium: 'medium',
      high: 'high',
      very_high: 'high', // OpenAI max is 'high'
    }
    return {
      reasoning_effort: effortMap[effort] || 'medium',
      temperature: undefined,
    }
  }

  // OpenRouter: uses reasoning.effort or reasoning.enabled
  if (providerId.includes('openrouter')) {
    if (id.includes('grok-4-fast')) {
      return { reasoning: { enabled: true } }
    }
    return {
      reasoning: {
        effort: effort === 'very_high' ? 'high' : effort,
      },
    }
  }

  // Qwen models: enable_thinking + thinking_budget
  if (id.includes('qwen') || id.includes('qwq')) {
    const budget = calculateBudget(effort, model.id, maxTokens)
    return {
      enable_thinking: true,
      thinking_budget: budget,
    }
  }

  // DeepSeek V3.1: thinking.type
  if (id.includes('deepseek-v3') || id.includes('deepseek-chat')) {
    return {
      thinking: { type: 'enabled' },
    }
  }

  // Gemini: extra_body with thinking_config
  if (id.includes('gemini')) {
    const budget = calculateBudget(effort, model.id, maxTokens)

    // Gemini 3 supports reasoning_effort
    if (id.includes('gemini-3')) {
      return { reasoning_effort: effort }
    }

    return {
      extra_body: {
        google: {
          thinking_config: {
            thinking_budget: budget,
            include_thoughts: true,
          },
        },
      },
    }
  }

  // Doubao: thinking.type or reasoningEffort
  if (id.includes('doubao')) {
    // Newer Doubao models support reasoningEffort
    if (id.match(/doubao-seed-1[.-][68]/)) {
      return { reasoningEffort: effort }
    }
    return {
      thinking: { type: effort === 'high' ? 'enabled' : 'auto' },
    }
  }

  // Hunyuan: enable_thinking
  if (id.includes('hunyuan')) {
    return { enable_thinking: true }
  }

  // Zhipu/GLM: thinking.type
  if (id.includes('glm')) {
    return { thinking: { type: 'enabled' } }
  }

  // Grok: reasoningEffort
  if (id.includes('grok')) {
    return { reasoningEffort: effort === 'very_high' ? 'high' : effort }
  }

  // MiMo and Kimi: thinking.type
  if (id.includes('mimo') || id.includes('kimi')) {
    return { thinking: { type: 'enabled' } }
  }

  // Default: try reasoning_effort
  return { reasoning_effort: effort }
}

/**
 * Get reasoning parameters for Google Gemini native API
 */
export function getGeminiReasoningParams(
  model: Model,
  effort?: ReasoningEffort,
  maxTokens?: number
): {
  thinkingConfig?: {
    thinkingBudget?: number
    thinkingLevel?: string
    includeThoughts?: boolean
  }
} {
  if (!effort || effort === 'off' || !isReasoningModel(model.id)) {
    return {}
  }

  const id = model.id.toLowerCase()

  // Gemini 3 uses thinkingLevel
  if (id.includes('gemini-3')) {
    const levelMap: Record<string, string> = {
      low: 'low',
      medium: 'medium',
      high: 'high',
      very_high: 'high',
    }
    return {
      thinkingConfig: {
        thinkingLevel: levelMap[effort] || 'medium',
        includeThoughts: true,
      },
    }
  }

  // Gemini 2 uses thinkingBudget
  const budget = calculateBudget(effort, model.id, maxTokens)
  return {
    thinkingConfig: {
      thinkingBudget: budget,
      includeThoughts: true,
    },
  }
}
