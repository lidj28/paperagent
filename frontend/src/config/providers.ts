/**
 * Built-in LLM Provider Configurations
 * 对齐国内外主流厂商（cherry-studio 风格）：
 * - 国际: OpenAI / Anthropic / Google Gemini / xAI Grok / Mistral / OpenRouter
 * - 国内: DeepSeek / Kimi(月之暗面) / 智谱 GLM / 通义千问 / 豆包 / 腾讯混元 / MiniMax / 讯飞星火 / 硅基流动
 * - 本地与中转: Ollama / NewAPI (其余服务可用 custom 自定义接入)
 *
 * 列表顺序即侧栏默认展示顺序（sortOrder 按此下标生成）。
 */
import type { BuiltInProviderConfig } from '@/types/provider'
import { DEFAULT_PROVIDER_CAPABILITIES } from '@/types/provider'

// ===== Built-in Provider Configurations =====

export const BUILT_IN_PROVIDERS: BuiltInProviderConfig[] = [
  // ==================== 国际主流 ====================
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
    type: 'xai',
    name: 'xAI Grok',
    defaultApiHost: 'https://api.x.ai/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'xai-...',
    helpUrl: 'https://console.x.ai/',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'xai',
  },
  {
    type: 'mistral',
    name: 'Mistral AI',
    defaultApiHost: 'https://api.mistral.ai/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://console.mistral.ai/api-keys',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      embeddings: true,
    },
    logo: 'mistral',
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

  // ==================== 国内主流 ====================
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
    type: 'moonshot',
    name: 'Kimi (月之暗面)',
    defaultApiHost: 'https://api.moonshot.cn/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://platform.moonshot.cn/console/api-keys',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'moonshot',
  },
  {
    type: 'zhipu',
    name: '智谱 GLM',
    defaultApiHost: 'https://open.bigmodel.cn/api/paas/v4',
    defaultModels: [],
    apiKeyPlaceholder: 'xxxxxxxx.xxxxxx',
    helpUrl: 'https://open.bigmodel.cn/usercenter/apikeys',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
      embeddings: true,
      webSearch: true,
    },
    logo: 'zhipu',
  },
  {
    type: 'dashscope',
    name: '通义千问 (阿里云百炼)',
    defaultApiHost: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://bailian.console.aliyun.com/?apiKey=1',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
      embeddings: true,
    },
    logo: 'dashscope',
  },
  {
    type: 'doubao',
    name: '豆包 (火山方舟)',
    defaultApiHost: 'https://ark.cn-beijing.volces.com/api/v3',
    defaultModels: [],
    apiKeyPlaceholder: 'xxxxxxxx-xxxx-...',
    helpUrl: 'https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'doubao',
  },
  {
    type: 'hunyuan',
    name: '腾讯混元',
    defaultApiHost: 'https://api.hunyuan.cloud.tencent.com/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://console.cloud.tencent.com/hunyuan/api-key',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
      vision: true,
    },
    logo: 'hunyuan',
  },
  {
    type: 'minimax',
    name: 'MiniMax',
    defaultApiHost: 'https://api.minimax.chat/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'eyJhbGci...',
    helpUrl: 'https://platform.minimaxi.com/user-center/basic-information/interface-key',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
    },
    logo: 'minimax',
  },
  {
    type: 'spark',
    name: '讯飞星火',
    defaultApiHost: 'https://spark-api-open.xf-yun.com/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'APIKey:APISecret',
    helpUrl: 'https://console.xfyun.cn/services/cbm',
    apiKeyRequired: true,
    endpointType: 'openai',
    capabilities: {
      ...DEFAULT_PROVIDER_CAPABILITIES,
      functionCall: true,
    },
    logo: 'spark',
  },
  {
    type: 'siliconflow',
    name: '硅基流动',
    defaultApiHost: 'https://api.siliconflow.cn/v1',
    defaultModels: [],
    apiKeyPlaceholder: 'sk-...',
    helpUrl: 'https://cloud.siliconflow.cn/account/ak',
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

  // ==================== 本地 / 中转 ====================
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

/** 内置厂商在列表中的默认排序（声明顺序） */
export function getBuiltInSortOrder(type: string): number {
  const index = BUILT_IN_PROVIDERS.findIndex((p) => p.type === type)
  return index === -1 ? 999 : index
}
