/**
 * Built-in LLM Provider Configurations
 */
import type { BuiltInProviderConfig, LLMModel } from '@/types/llm'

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
  },
  {
    type: 'anthropic',
    name: 'Anthropic',
    defaultApiHost: 'https://api.anthropic.com',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-ant-...',
    helpUrl: 'https://console.anthropic.com/settings/keys',
    apiKeyRequired: true,
  },
  {
    type: 'google',
    name: 'Google Gemini',
    defaultApiHost: 'https://generativelanguage.googleapis.com/v1beta',
    defaultModels: [],
    apiKeyPlaceholder: 'AI...',
    helpUrl: 'https://aistudio.google.com/apikey',
    apiKeyRequired: true,
  },
  {
    type: 'deepseek',
    name: 'DeepSeek',
    defaultApiHost: 'https://api.deepseek.com/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://platform.deepseek.com/api_keys',
    apiKeyRequired: true,
  },
  {
    type: 'ollama',
    name: 'Ollama (Local)',
    defaultApiHost: 'http://localhost:11434',
    defaultModels: [],
    apiKeyPlaceholder: '(不需要 API Key)',
    helpUrl: 'https://ollama.ai/',
    apiKeyRequired: false,
  },
  {
    type: 'siliconflow',
    name: '硅基流动',
    defaultApiHost: 'https://api.siliconflow.cn/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://cloud.siliconflow.cn/',
    apiKeyRequired: true,
  },
  {
    type: 'yi',
    name: '零一万物',
    defaultApiHost: 'https://api.lingyiwanwu.com/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://platform.lingyiwanwu.com/',
    apiKeyRequired: true,
  },
  {
    type: 'zhipu',
    name: '智谱 AI',
    defaultApiHost: 'https://open.bigmodel.cn/api/paas/v4',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://open.bigmodel.cn/',
    apiKeyRequired: true,
  },
  {
    type: 'newapi',
    name: 'NewAPI',
    defaultApiHost: 'http://localhost:3000/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://github.com/Calcium-Ion/new-api',
    apiKeyRequired: true,
  },
]

export function getBuiltInProviderConfig(type: string): BuiltInProviderConfig | undefined {
  return BUILT_IN_PROVIDERS.find((p) => p.type === type)
}
