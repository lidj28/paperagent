/**
 * Enhanced Provider Type Definitions
 * Aligned with Cherry-Studio architecture
 */

// ==================== Provider Types ====================

export type BuiltInProviderType =
  | 'openai'
  | 'anthropic'
  | 'google'
  | 'azure-openai'
  | 'deepseek'
  | 'ollama'
  | 'siliconflow'
  | 'yi'
  | 'zhipu'
  | 'moonshot'
  | 'groq'
  | 'mistral'
  | 'cohere'
  | 'newapi'
  // New providers
  | 'openrouter'
  | 'together'
  | 'fireworks'
  | 'perplexity'
  | 'github-models'
  | 'baichuan'
  | 'minimax'
  | 'stepfun'
  | 'doubao'
  | 'hunyuan'
  | 'spark'
  | 'xai'
  | 'sambanova'
  | 'jina'
  | 'giteeai'

export type ProviderType = BuiltInProviderType | 'custom'

// ==================== Provider Capabilities ====================

/**
 * Provider-level capabilities
 */
export interface ProviderCapabilities {
  /** Supports streaming responses */
  streaming: boolean
  /** Supports function/tool calling */
  functionCall: boolean
  /** Supports vision/image input */
  vision: boolean
  /** Supports embeddings API */
  embeddings: boolean
  /** Supports audio input */
  audio: boolean
  /** Supports reasoning effort parameter (o1 models) */
  reasoningEffort: boolean
  /** Supports web search integration */
  webSearch: boolean
}

/**
 * Model-level capabilities
 */
export interface ModelCapabilities {
  /** Supports text generation */
  text: boolean
  /** Supports streaming */
  stream: boolean
  /** Supports vision/image input */
  vision: boolean
  /** Supports function/tool calling */
  functionCall: boolean
  /** Supports embeddings generation */
  embedding: boolean
  /** Is a reasoning model (o1, etc.) */
  reasoning: boolean
}

// ==================== API Configuration ====================

export type EndpointType =
  | 'openai'           // Standard OpenAI-compatible
  | 'openai-responses' // OpenAI Responses API (o1)
  | 'anthropic'        // Anthropic Claude
  | 'gemini'           // Google Gemini
  | 'azure-openai'     // Azure OpenAI
  | 'ollama'           // Ollama local
  | 'embeddings'       // Embeddings endpoint
  | 'rerank'           // Reranking endpoint

/**
 * API configuration for custom providers
 */
export interface ApiConfig {
  /** Base URL for API */
  host: string
  /** API key */
  key: string
  /** Custom headers */
  headers?: Record<string, string>
  /** Timeout in ms */
  timeout?: number
  /** Proxy URL */
  proxy?: string
}

// ==================== Provider API Options ====================

/**
 * Provider-specific API behavior flags
 * Mirrors cherry-studio's ProviderApiOptions for compatibility quirks
 */
export interface ProviderApiOptions {
  /** Provider does not support array content (e.g., some smaller providers) */
  isNotSupportArrayContent?: boolean
  /** Provider does not support stream_options.include_usage */
  isNotSupportStreamOptions?: boolean
  /** Provider supports developer role (OpenAI o1+) */
  isSupportDeveloperRole?: boolean
  /** Provider supports service tier selection */
  isSupportServiceTier?: boolean
  /** Provider does not support extended thinking / enable_thinking */
  isNotSupportEnableThinking?: boolean
  /** Provider does not support system message role */
  isNotSupportSystemRole?: boolean
}

// ==================== Model Definition ====================

/**
 * Pricing information per 1M tokens
 */
export interface ModelPricing {
  /** Input price per 1M tokens */
  input: number
  /** Output price per 1M tokens */
  output: number
  /** Currency code */
  currency: 'USD' | 'CNY'
}

/**
 * LLM Model definition
 */
export interface Model {
  /** Unique model identifier */
  id: string
  /** Display name */
  name: string
  /** Provider this model belongs to */
  providerId: string
  /** Model group/family (e.g., "GPT-4", "Claude 3") */
  group?: string
  /** Endpoint type for API calls */
  endpointType?: EndpointType
  /** Context window size in tokens */
  contextLength: number
  /** Maximum output tokens */
  maxOutputTokens?: number
  /** Model capabilities */
  capabilities: ModelCapabilities
  /** Pricing information */
  pricing?: ModelPricing
  /** Is user-defined custom model */
  isCustom?: boolean
  /** Model description */
  description?: string
  /** Release date */
  releaseDate?: string
  /** Is deprecated */
  deprecated?: boolean
}

// ==================== Provider Definition ====================

/**
 * LLM Provider configuration
 */
export interface Provider {
  /** Unique provider ID */
  id: string
  /** Provider type */
  type: ProviderType
  /** Display name */
  name: string
  /** API host URL (OpenAI-compatible endpoint) */
  apiHost: string
  /** Anthropic-specific API host (dual endpoint support) */
  anthropicApiHost?: string
  /** API key (encrypted in storage) */
  apiKey: string
  /** API version (e.g., Azure OpenAI) */
  apiVersion?: string
  /** Available models */
  models: Model[]
  /** Is provider enabled */
  enabled: boolean
  /** Is system built-in provider */
  isBuiltIn: boolean
  /** Provider capabilities */
  capabilities?: ProviderCapabilities
  /** Custom headers for API requests */
  customHeaders?: Record<string, string>
  /** API timeout in ms */
  timeout?: number
  /** Sort order for display */
  sortOrder?: number
  /** Provider logo/icon URL */
  logo?: string
  /** Service tier (OpenAI) */
  serviceTier?: 'auto' | 'default' | 'flex' | 'priority'
  /** Authentication type */
  authType?: 'apiKey' | 'oauth'
  /** Provider-specific API behavior options */
  apiOptions?: ProviderApiOptions
  /** Rate limit (requests per minute) */
  rateLimit?: number
  /** User notes */
  notes?: string
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt: string
}

/**
 * Currently active model selection
 */
export interface ActiveModel {
  providerId: string
  modelId: string
}

// ==================== Built-in Provider Config ====================

/**
 * Built-in provider configuration template
 */
export interface BuiltInProviderConfig {
  type: BuiltInProviderType
  name: string
  defaultApiHost: string
  /** Anthropic-specific API host (for dual endpoint providers) */
  defaultAnthropicApiHost?: string
  defaultModels: Model[]
  apiKeyPlaceholder: string
  helpUrl: string
  /** Whether API key is required */
  apiKeyRequired: boolean
  /** Default capabilities */
  capabilities: ProviderCapabilities
  /** Logo URL */
  logo?: string
  /** Endpoint type */
  endpointType: EndpointType
  /** Default API options / compatibility flags */
  apiOptions?: ProviderApiOptions
}

// ==================== Connection Test ====================

export interface TestConnectionResult {
  success: boolean
  error?: string
  models?: Model[]
  latency?: number
}

// ==================== Provider Groups ====================

export type ProviderGroup = 'international' | 'china' | 'local' | 'custom'

export interface ProviderGroupConfig {
  id: ProviderGroup
  name: string
  description: string
  providers: BuiltInProviderType[]
}

export const PROVIDER_GROUPS: ProviderGroupConfig[] = [
  {
    id: 'international',
    name: '国际服务',
    description: '需要科学上网',
    providers: ['openai', 'anthropic', 'google', 'azure-openai', 'groq', 'mistral', 'cohere', 'openrouter', 'together', 'fireworks', 'perplexity', 'github-models', 'xai', 'sambanova', 'jina'],
  },
  {
    id: 'china',
    name: '国内服务',
    description: '国内可直连',
    providers: ['deepseek', 'siliconflow', 'yi', 'zhipu', 'moonshot', 'baichuan', 'minimax', 'stepfun', 'doubao', 'hunyuan', 'spark', 'giteeai'],
  },
  {
    id: 'local',
    name: '本地部署',
    description: '本地运行',
    providers: ['ollama'],
  },
  {
    id: 'custom',
    name: '自定义',
    description: '兼容 OpenAI API',
    providers: ['newapi'],
  },
]

// ==================== Default Capabilities ====================

export const DEFAULT_PROVIDER_CAPABILITIES: ProviderCapabilities = {
  streaming: true,
  functionCall: false,
  vision: false,
  embeddings: false,
  audio: false,
  reasoningEffort: false,
  webSearch: false,
}

export const DEFAULT_MODEL_CAPABILITIES: ModelCapabilities = {
  text: true,
  stream: true,
  vision: false,
  functionCall: false,
  embedding: false,
  reasoning: false,
}

// ==================== Type Guards ====================

export function isEmbeddingModel(model: Model): boolean {
  return model.capabilities.embedding || /embed|bge-|e5-|gte-|jina/i.test(model.id)
}

export function isVisionModel(model: Model): boolean {
  return model.capabilities.vision || /vision|4o|gemini-pro-vision/i.test(model.id)
}

export function isReasoningModel(model: Model): boolean {
  return model.capabilities.reasoning || /^o1|^o3/i.test(model.id)
}

export function isFunctionCallModel(model: Model): boolean {
  return model.capabilities.functionCall
}
