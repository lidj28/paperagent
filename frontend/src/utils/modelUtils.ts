/**
 * Model utilities — grouping and normalization for provider model lists
 */
import type { LLMModel } from '@/types/llm'

/**
 * Derive a display group from a model id.
 *
 * "gpt-4o-mini" → "gpt-4o", "claude-3-5-sonnet-20241022" → "claude-3-5",
 * "gemini-2.0-flash" → "gemini-2.0", "deepseek-chat" → "deepseek",
 * "anthropic/claude-3.5-sonnet" → "claude-3.5", "text-embedding-3-small" → "embedding"
 */
export function getDefaultGroupName(modelId: string): string {
  if (!modelId) return '其他'
  // openrouter 风格 "vendor/model" → 取斜杠后的部分
  const base = (modelId.includes('/') ? modelId.split('/').pop()! : modelId).toLowerCase()
  const parts = base.split(/[-_]/).filter(Boolean)
  if (parts.length === 0) return '其他'
  if (parts.length === 1) return parts[0]

  // embedding 系列单独归组
  if (parts.includes('embedding') || parts.includes('embed')) return 'embedding'

  // 首段 + 后续以数字开头的版本段（最多再取 2 段）: claude-3-5-sonnet → claude-3-5
  let group = parts[0]
  for (let i = 1; i < Math.min(parts.length, 3); i++) {
    if (/^\d/.test(parts[i])) {
      group += `-${parts[i]}`
    } else {
      break
    }
  }
  return group
}

/**
 * Normalize a model object fetched from `POST /api/llm/models` into a complete LLMModel.
 *
 * 后端返回的字段不完整（缺 providerId/group，capabilities 里工具调用叫 `tools`），
 * 这里补全默认值，保证进入 store 的模型满足前端 Model 类型。
 */
export function normalizeFetchedModel(raw: Record<string, any>, providerId: string): LLMModel {
  const id = String(raw.id ?? '')
  const caps = (raw.capabilities ?? {}) as Record<string, any>
  return {
    id,
    name: raw.name || id,
    providerId,
    group: raw.group || getDefaultGroupName(id),
    endpointType: raw.endpointType,
    contextLength: Number(raw.contextLength) > 0 ? Number(raw.contextLength) : 128000,
    maxOutputTokens: raw.maxOutputTokens,
    capabilities: {
      text: caps.text ?? true,
      stream: caps.stream ?? true,
      vision: caps.vision ?? /vision|4o|gemini/i.test(id),
      functionCall: caps.functionCall ?? caps.tools ?? false,
      embedding: caps.embedding ?? /embed|bge-|e5-|gte-|jina/i.test(id),
      reasoning: caps.reasoning ?? /^o[134]|reason|thinking|-r1/i.test(id),
    },
    isCustom: raw.isCustom ?? false,
  }
}

export interface ModelGroup {
  group: string
  models: LLMModel[]
}

/** Group models by their group field (fallback to derived group), sorted by group name */
export function groupModels(models: LLMModel[]): ModelGroup[] {
  const map = new Map<string, LLMModel[]>()
  for (const m of models) {
    const g = m.group || getDefaultGroupName(m.id)
    const list = map.get(g)
    if (list) {
      list.push(m)
    } else {
      map.set(g, [m])
    }
  }
  return [...map.entries()]
    .map(([group, ms]) => ({ group, models: ms }))
    .sort((a, b) => a.group.localeCompare(b.group))
}
