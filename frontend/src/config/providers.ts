/**
 * Built-in LLM Provider Configurations
 * Simplified to 8 core providers following Cherry-Studio approach
 *
 * Other providers can be added via:
 * - NewAPI/OneAPI (自定义中转，支持所有 OpenAI 兼容服务)
 * - OpenRouter (聚合多模型)
 * - Custom provider (用户自定义)
 */
import type { BuiltInProviderConfig } from '@/types/provider'
import { DEFAULT_PROVIDER_CAPABILITIES } from '@/types/provider'

// ===== Built-in Provider Configurations =====

export const BUILT_IN_PROVIDERS: BuiltInProviderConfig[] = [
  {
    type: 'openai',
    name: 'OpenAI',
    defaultApiHost: 'https://api.openai.com/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://platform.openai.com/api-keys',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
      embeddings: true,
      reasoningEffort: true,
    },
    logo: 'openai',
    apiOptions: {
      isSupportDeveloperRole: true,
      isSupportServiceTier: true,
    },
  },
  {
    type: 'anthropic',
    name: 'Anthropic',
    defaultApiHost: 'https://api.anthropic.com',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-ant-...',
    helpUrl: 'https://console.anthropic.com/settings/keys',
    apiKeyRequired: true,
    endpointType: 'anthropic',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'anthropic',
  },
  {
    type: 'google',
    name: 'Google Gemini',
    defaultApiHost: 'https://generativelanguage.googleapis.com/v1beta',
    defaultModels: [],
    apiKeyPlaceholder: 'AI...',
    helpUrl: 'https://aistudio.google.com/apikey',
    apiKeyRequired: true,
    endpointType: 'gemini',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
      webSearch: true,
    },
    logo: 'google',
  },
  {
    type: 'deepseek',
    name: 'DeepSeek',
    defaultApiHost: 'https://api.deepseek.com/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://platform.deepseek.com/api_keys',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
    },
    logo: 'deepseek',
  },
  {
    type: 'ollama',
    name: 'Ollama (Local)',
    defaultApiHost: 'http://localhost:11434',
    defaultModels: [],
    apiKeyPlaceholder: '(不需要 API Key)',
    helpUrl: 'https://ollama.ai/',
    apiKeyRequired: false,
    endpointType: 'ollama',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      embeddings: true,
    },
    logo: 'ollama',
  },
  {
    type: 'siliconflow',
    name: '硅基流动',
    defaultApiHost: 'https://api.siliconflow.cn/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://cloud.siliconflow.cn/',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
      embeddings: true,
    },
    logo: 'siliconflow',
  },
  {
    type: 'openrouter',
    name: 'OpenRouter',
    defaultApiHost: 'https://openrouter.ai/api/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-or-...',
    helpUrl: 'https://openrouter.ai/keys',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'openrouter',
  },
  {
    type: 'newapi',
    name: 'NewAPI / OneAPI',
    defaultApiHost: 'http://localhost:3000/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://github.com/Calcium-Ion/new-api',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'newapi',
  },
]

export function getBuiltInProviderConfig(type: string): BuiltInProviderConfig | undefined {
  return BUILT_IN_PROVIDERS.find((p) => p.type === type)
}

/**
 * Get providers by group
 */
export function getProvidersByGroup(group: 'international' | 'china' | 'local' | 'custom'): BuiltInProviderConfig[] {
  const groupMap: Record<string, string[]> = {
    international: ['openai', 'anthropic', 'google', 'openrouter'],
    china: ['deepseek', 'siliconflow'],
    local: ['ollama'],
    custom: ['newapi'],
  }
  return BUILT_IN_PROVIDERS.filter((p) => groupMap[group]?.includes(p.type))
}
